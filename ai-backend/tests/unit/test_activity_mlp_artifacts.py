import json
from pathlib import Path

import numpy as np
import pytest

from nasj_ai.mlops.lineage import DatasetLineageRecord
from nasj_ai.wellness.tinyml.artifacts import (
    load_mlp_artifact_bundle,
    save_mlp_artifact_bundle,
)
from nasj_ai.wellness.tinyml.features import feature_names
from nasj_ai.wellness.tinyml.mlp import (
    MLPCandidateConfig,
    apply_standardizer,
    fit_standardizer,
    numpy_mlp_forward,
    train_mlp,
)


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


def test_mlp_artifact_roundtrip_immutability_and_tamper_detection(tmp_path: Path) -> None:
    rng = np.random.default_rng(42)
    f_names = feature_names(include_temporal=True, include_fft=False)
    X_raw = rng.normal(size=(32, len(f_names)))
    y = ["walking", "manual_work_proxy", "stationary_proxy", "other"] * 8
    mean, scale = fit_standardizer(X_raw)
    X_scaled = apply_standardizer(X_raw, mean, scale)
    cand = MLPCandidateConfig(
        run_name="test-mlp", hidden_layer_sizes=[16], batch_size=16, max_iter=20
    )
    clf, _ = train_mlp(X_scaled, y, cand, seed=42)

    saved = save_mlp_artifact_bundle(
        output_dir=tmp_path / "mlp",
        version="v0.1.0",
        artifact_name="test-mlp",
        clf=clf,
        scaler_mean=mean,
        scaler_scale=scale,
        feat_names=f_names,
        class_labels=[str(c) for c in clf.classes_],
        training_config=cand.model_dump(mode="json"),
        evaluation_report={"validation_multiclass": {"macro_f1": 0.5, "balanced_accuracy": 0.5}},
        lineage=_dummy_lineage(),
        mlflow_run_id="run_mlp_abc",
        label_mapping={"A": "walking"},
    )

    loaded = load_mlp_artifact_bundle(
        saved,
        expected_feature_names=f_names,
        expected_labels=("walking", "manual_work_proxy", "stationary_proxy", "other"),
    )
    np_probs = numpy_mlp_forward(
        X_raw,
        mean=loaded.scaler_mean,
        scale=loaded.scaler_scale,
        coefs=loaded.coefs,
        intercepts=loaded.intercepts,
    )
    assert np.allclose(np_probs, loaded.model.predict_proba(X_scaled), atol=1e-6)

    with pytest.raises(FileExistsError):
        save_mlp_artifact_bundle(
            output_dir=tmp_path / "mlp",
            version="v0.1.0",
            artifact_name="test-mlp",
            clf=clf,
            scaler_mean=mean,
            scaler_scale=scale,
            feat_names=f_names,
            class_labels=[str(c) for c in clf.classes_],
            training_config={},
            evaluation_report={},
            lineage=_dummy_lineage(),
            mlflow_run_id="run_mlp_abc",
            label_mapping={"A": "walking"},
        )

    with pytest.raises(ValueError, match="Feature names/ordering mismatch"):
        load_mlp_artifact_bundle(saved, expected_feature_names=["wrong_feature"])

    manifest_path = saved / "manifest.json"
    orig_manifest = manifest_path.read_text(encoding="utf-8")
    raw = json.loads(orig_manifest)
    raw["feature_schema_version"] = "9.9.9"
    manifest_path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="Incompatible feature_schema_version"):
        load_mlp_artifact_bundle(saved)
    manifest_path.write_text(orig_manifest, encoding="utf-8")

    (saved / "network_parameters.npz").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        load_mlp_artifact_bundle(saved)
