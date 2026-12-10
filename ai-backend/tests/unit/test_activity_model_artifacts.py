import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from sklearn.ensemble import RandomForestClassifier

from nasj_ai.mlops.lineage import DatasetLineageRecord
from nasj_ai.wellness.tinyml.artifacts import (
    load_rf_artifact_bundle,
    save_rf_artifact_bundle,
)
from nasj_ai.wellness.tinyml.features import feature_names


def _dummy_lineage() -> DatasetLineageRecord:
    return DatasetLineageRecord(
        dataset_name="wisdm_watch_activity",
        dataset_version="v0.1.0",
        dataset_identity="wisdm_watch_activity:v0.1.0:1234567890ab",
        source_dataset="uci_507",
        manifest_checksum="a" * 64,
        schema_version="1.0.0",
        config_checksum="b" * 64,
        selected_features=["accel_x_g"],
        label_taxonomy="development_proxy_4class",
        data_provenance="public_research",
        license="CC BY 4.0",
        qualification_status="qualified_for_prototype",
    )


def test_rf_artifact_roundtrip_immutability_and_tamper_detection(tmp_path: Path) -> None:
    rng = np.random.default_rng(42)
    f_names = feature_names(include_temporal=True, include_fft=False)
    X = rng.normal(size=(20, len(f_names)))
    y = ["walking", "manual_work_proxy", "stationary_proxy", "other"] * 5
    clf = RandomForestClassifier(n_estimators=5, max_depth=3, random_state=42).fit(X, y)

    saved = save_rf_artifact_bundle(
        output_dir=tmp_path / "rf",
        version="v0.1.0",
        artifact_name="test-rf",
        clf=clf,
        feat_names=f_names,
        class_labels=[str(c) for c in clf.classes_],
        training_config={"n_estimators": 5, "created_at": datetime.now(tz=UTC).isoformat()},
        evaluation_report={"validation_multiclass": {"macro_f1": 0.5, "balanced_accuracy": 0.5}},
        lineage=_dummy_lineage(),
        mlflow_run_id="run_abc",
        label_mapping={"A": "walking"},
    )

    loaded = load_rf_artifact_bundle(
        saved,
        expected_feature_names=f_names,
        expected_labels=("walking", "manual_work_proxy", "stationary_proxy", "other"),
    )
    assert list(loaded.model.predict(X)) == list(clf.predict(X))

    # Overwrite prevented
    with pytest.raises(FileExistsError):
        save_rf_artifact_bundle(
            output_dir=tmp_path / "rf",
            version="v0.1.0",
            artifact_name="test-rf",
            clf=clf,
            feat_names=f_names,
            class_labels=[str(c) for c in clf.classes_],
            training_config={},
            evaluation_report={},
            lineage=_dummy_lineage(),
            mlflow_run_id="run_abc",
            label_mapping={"A": "walking"},
        )

    # Incompatible feature schema rejected
    with pytest.raises(ValueError, match="Feature names/ordering mismatch"):
        load_rf_artifact_bundle(saved, expected_feature_names=["wrong_feature"])

    # Incompatible manifest schema version rejected
    manifest_path = saved / "manifest.json"
    orig_manifest = manifest_path.read_text(encoding="utf-8")
    raw = json.loads(orig_manifest)
    raw["feature_schema_version"] = "9.9.9"
    manifest_path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="Incompatible feature_schema_version"):
        load_rf_artifact_bundle(saved)
    manifest_path.write_text(orig_manifest, encoding="utf-8")

    # Tampered model.joblib detected
    (saved / "model.joblib").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        load_rf_artifact_bundle(saved)
