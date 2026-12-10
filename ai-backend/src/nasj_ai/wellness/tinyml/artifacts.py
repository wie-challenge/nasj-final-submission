"""Strict versioned Random Forest model artifact packaging and verification."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from pydantic import Field
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier

from nasj_ai.mlops.lineage import DatasetLineageRecord
from nasj_ai.mlops.registry_gate import is_research_artifact_sha256
from nasj_ai.schemas.common import StrictModel
from nasj_ai.wellness.contracts.common import Sha256Hex, VersionStr
from nasj_ai.wellness.datasets.storage import publish_release, sha256_file, write_json
from nasj_ai.wellness.tinyml.features import FEATURE_SCHEMA_VERSION


class ModelArtifactManifest(StrictModel):
    """Versioned manifest for a development Random Forest artifact bundle."""

    artifact_name: str = Field(min_length=1, max_length=128)
    artifact_version: str = Field(min_length=1, max_length=64)
    created_at: datetime
    model_type: str = "RandomForestClassifier"
    serialization_format: str = "joblib"
    python_version: str
    scikit_learn_version: str
    joblib_version: str
    feature_schema_version: VersionStr
    feature_count: int = Field(ge=1)
    class_labels: list[str] = Field(min_length=2)
    dataset_lineage: DatasetLineageRecord
    mlflow_run_id: str = Field(min_length=1, max_length=64)
    approval_status: str = "development_only_unapproved"
    file_checksums: dict[str, Sha256Hex] = Field(min_length=1)
    security_note: str = (
        "Checksums detect corruption only, not cryptographic authenticity. "
        "Load only trusted artifacts produced by the NASJ pipeline."
    )


@dataclass(frozen=True)
class LoadedRFArtifact:
    """Verified Random Forest artifact bundle loaded from disk."""

    model: RandomForestClassifier
    manifest: ModelArtifactManifest
    feature_names: list[str]
    class_labels: list[str]


def save_rf_artifact_bundle(
    *,
    output_dir: Path,
    version: str,
    artifact_name: str,
    clf: RandomForestClassifier,
    feat_names: list[str],
    class_labels: list[str],
    training_config: dict[str, Any],
    evaluation_report: dict[str, Any],
    lineage: DatasetLineageRecord,
    mlflow_run_id: str,
    label_mapping: dict[str, str],
) -> Path:
    """Atomically package a trained Random Forest model and metadata bundle."""
    release_dir = output_dir / version
    if release_dir.exists():
        raise FileExistsError(f"Model artifact release already exists: {release_dir}")

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir, prefix=f".staging_{version}_") as tmp:
        staging = Path(tmp)
        model_path = staging / "model.joblib"
        joblib.dump(clf, model_path, compress=3)

        write_json(
            {
                "feature_schema_version": FEATURE_SCHEMA_VERSION,
                "feature_count": len(feat_names),
                "feature_names": feat_names,
            },
            staging / "feature_schema.json",
        )
        write_json(label_mapping, staging / "label_mapping.json")
        write_json(training_config, staging / "training_config.json")
        write_json(evaluation_report, staging / "evaluation_report.json")

        val_mc = evaluation_report.get("validation_multiclass", {})
        card = (
            f"# {artifact_name} ({version})\n\n"
            f"- **Status**: Development artifact only (not approved for production).\n"
            f"- **MLflow Run ID**: `{mlflow_run_id}`\n"
            f"- **Dataset**: `{lineage.dataset_identity}`\n"
            f"- **Validation Macro F1**: `{val_mc.get('macro_f1', 'N/A')}`\n"
            f"- **Validation Balanced Accuracy**: `{val_mc.get('balanced_accuracy', 'N/A')}`\n"
            f"- **Limitations**: Trained on WISDM ADL proxies; "
            "not validated on Tunisian artisan craft.\n"
        )
        (staging / "model_card.md").write_text(card, encoding="utf-8")

        checksums = {
            fname: sha256_file(staging / fname)
            for fname in (
                "model.joblib",
                "feature_schema.json",
                "label_mapping.json",
                "training_config.json",
                "evaluation_report.json",
                "model_card.md",
            )
        }

        manifest = ModelArtifactManifest(
            artifact_name=artifact_name,
            artifact_version=version,
            created_at=datetime.now(tz=UTC),
            python_version=sys.version.split()[0],
            scikit_learn_version=pkg_version("scikit-learn"),
            joblib_version=pkg_version("joblib"),
            feature_schema_version=FEATURE_SCHEMA_VERSION,
            feature_count=len(feat_names),
            class_labels=class_labels,
            dataset_lineage=lineage,
            mlflow_run_id=mlflow_run_id,
            file_checksums=checksums,
        )
        write_json(manifest.model_dump(mode="json"), staging / "manifest.json")
        publish_release(staging, release_dir)

    return release_dir


def _load_checked_joblib(artifact_dir: Path, manifest: ModelArtifactManifest) -> Any:
    model_path = artifact_dir / "model.joblib"
    # Bind checksum verification to the file handle passed to the loader.
    with model_path.open("rb") as source:
        actual = hashlib.file_digest(source, "sha256").hexdigest()
        if is_research_artifact_sha256(actual):
            raise PermissionError("Research-only checkpoint cannot be loaded as a TinyML model.")
        if manifest.file_checksums.get("model.joblib") != actual:
            raise ValueError("Missing or mismatched model.joblib checksum")
        source.seek(0)
        return joblib.load(source)


def load_rf_artifact_bundle(
    artifact_dir: Path,
    *,
    expected_feature_names: list[str] | None = None,
    expected_labels: tuple[str, ...] | None = None,
) -> LoadedRFArtifact:
    """Strictly verify checksums, feature schema, labels, and runtime before loading joblib."""
    manifest_path = artifact_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing manifest.json in {artifact_dir}")
    manifest = ModelArtifactManifest.model_validate(
        json.loads(manifest_path.read_text(encoding="utf-8"))
    )

    for fname, expected_sha in manifest.file_checksums.items():
        fpath = artifact_dir / fname
        if not fpath.exists():
            raise FileNotFoundError(f"Missing artifact file '{fname}'")
        actual_sha = sha256_file(fpath)
        if actual_sha != expected_sha:
            raise ValueError(f"Checksum mismatch for '{fname}'")

    if manifest.feature_schema_version != FEATURE_SCHEMA_VERSION:
        raise ValueError(f"Incompatible feature_schema_version: {manifest.feature_schema_version}")

    current_sklearn = pkg_version("scikit-learn")
    if manifest.scikit_learn_version != current_sklearn:
        raise RuntimeError(
            f"scikit-learn version mismatch: artifact={manifest.scikit_learn_version}, "
            f"runtime={current_sklearn}"
        )

    feat_schema = json.loads((artifact_dir / "feature_schema.json").read_text(encoding="utf-8"))
    feat_names = list(feat_schema["feature_names"])
    if expected_feature_names is not None and feat_names != expected_feature_names:
        raise ValueError("Feature names/ordering mismatch against expected schema")

    if expected_labels is not None and set(manifest.class_labels) != set(expected_labels):
        raise ValueError("Class labels mismatch against expected taxonomy")

    model = _load_checked_joblib(artifact_dir, manifest)
    if not isinstance(model, RandomForestClassifier):
        raise TypeError(f"Expected RandomForestClassifier, got {type(model).__name__}")

    return LoadedRFArtifact(
        model=model,
        manifest=manifest,
        feature_names=feat_names,
        class_labels=manifest.class_labels,
    )


@dataclass(frozen=True)
class LoadedMLPArtifact:
    """Verified MLP artifact bundle with numeric weights and scaler parameters."""

    model: MLPClassifier
    manifest: ModelArtifactManifest
    feature_names: list[str]
    class_labels: list[str]
    scaler_mean: np.ndarray
    scaler_scale: np.ndarray
    coefs: list[np.ndarray]
    intercepts: list[np.ndarray]


def save_mlp_artifact_bundle(
    *,
    output_dir: Path,
    version: str,
    artifact_name: str,
    clf: MLPClassifier,
    scaler_mean: np.ndarray,
    scaler_scale: np.ndarray,
    feat_names: list[str],
    class_labels: list[str],
    training_config: dict[str, Any],
    evaluation_report: dict[str, Any],
    lineage: DatasetLineageRecord,
    mlflow_run_id: str,
    label_mapping: dict[str, str],
) -> Path:
    """Atomically package a trained MLP, numeric NPZ weights, scaler params, and manifest."""
    release_dir = output_dir / version
    if release_dir.exists():
        raise FileExistsError(f"Model artifact release already exists: {release_dir}")

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir, prefix=f".staging_{version}_") as tmp:
        staging = Path(tmp)
        joblib.dump(clf, staging / "model.joblib", compress=3)

        npz_payload: dict[str, np.ndarray] = {
            "scaler_mean": np.asarray(scaler_mean, dtype=np.float64),
            "scaler_scale": np.asarray(scaler_scale, dtype=np.float64),
        }
        for i, (w, b) in enumerate(zip(clf.coefs_, clf.intercepts_, strict=True)):
            npz_payload[f"coef_{i}"] = np.asarray(w, dtype=np.float64)
            npz_payload[f"intercept_{i}"] = np.asarray(b, dtype=np.float64)
        np.savez(staging / "network_parameters.npz", **npz_payload)  # type: ignore[arg-type]

        write_json(
            {
                "mean": [float(v) for v in scaler_mean],
                "scale": [float(v) for v in scaler_scale],
                "feature_names": feat_names,
            },
            staging / "scaler_parameters.json",
        )
        write_json(
            {
                "feature_schema_version": FEATURE_SCHEMA_VERSION,
                "feature_count": len(feat_names),
                "feature_names": feat_names,
            },
            staging / "feature_schema.json",
        )
        write_json(label_mapping, staging / "label_mapping.json")
        write_json(training_config, staging / "training_config.json")
        write_json(evaluation_report, staging / "evaluation_report.json")

        val_mc = evaluation_report.get("validation_multiclass", {})
        card = (
            f"# {artifact_name} ({version})\n\n"
            f"- **Status**: Development artifact only (not approved for production).\n"
            f"- **Model Type**: `MLPClassifier` (ReLU + softmax)\n"
            f"- **MLflow Run ID**: `{mlflow_run_id}`\n"
            f"- **Dataset**: `{lineage.dataset_identity}`\n"
            f"- **Validation Macro F1**: `{val_mc.get('macro_f1', 'N/A')}`\n"
            f"- **Validation Balanced Accuracy**: `{val_mc.get('balanced_accuracy', 'N/A')}`\n"
            "- **Limitations**: Trained on WISDM ADL proxies; "
            "not validated on Tunisian artisan craft or ESP32-S3 hardware.\n"
        )
        (staging / "model_card.md").write_text(card, encoding="utf-8")

        checksums = {
            fname: sha256_file(staging / fname)
            for fname in (
                "model.joblib",
                "network_parameters.npz",
                "scaler_parameters.json",
                "feature_schema.json",
                "label_mapping.json",
                "training_config.json",
                "evaluation_report.json",
                "model_card.md",
            )
        }
        manifest = ModelArtifactManifest(
            artifact_name=artifact_name,
            artifact_version=version,
            created_at=datetime.now(tz=UTC),
            model_type="MLPClassifier",
            python_version=sys.version.split()[0],
            scikit_learn_version=pkg_version("scikit-learn"),
            joblib_version=pkg_version("joblib"),
            feature_schema_version=FEATURE_SCHEMA_VERSION,
            feature_count=len(feat_names),
            class_labels=class_labels,
            dataset_lineage=lineage,
            mlflow_run_id=mlflow_run_id,
            file_checksums=checksums,
        )
        write_json(manifest.model_dump(mode="json"), staging / "manifest.json")
        publish_release(staging, release_dir)

    return release_dir


def load_mlp_artifact_bundle(
    artifact_dir: Path,
    *,
    expected_feature_names: list[str] | None = None,
    expected_labels: tuple[str, ...] | None = None,
) -> LoadedMLPArtifact:
    """Strictly verify checksums, feature schema, labels, and NPZ weights before loading."""
    manifest_path = artifact_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing manifest.json in {artifact_dir}")
    manifest = ModelArtifactManifest.model_validate(
        json.loads(manifest_path.read_text(encoding="utf-8"))
    )

    for fname, expected_sha in manifest.file_checksums.items():
        fpath = artifact_dir / fname
        if not fpath.exists():
            raise FileNotFoundError(f"Missing artifact file '{fname}'")
        if sha256_file(fpath) != expected_sha:
            raise ValueError(f"Checksum mismatch for '{fname}'")

    if manifest.feature_schema_version != FEATURE_SCHEMA_VERSION:
        raise ValueError(f"Incompatible feature_schema_version: {manifest.feature_schema_version}")

    current_sklearn = pkg_version("scikit-learn")
    if manifest.scikit_learn_version != current_sklearn:
        raise RuntimeError(
            f"scikit-learn version mismatch: artifact={manifest.scikit_learn_version}, "
            f"runtime={current_sklearn}"
        )

    feat_schema = json.loads((artifact_dir / "feature_schema.json").read_text(encoding="utf-8"))
    feat_names = list(feat_schema["feature_names"])
    if expected_feature_names is not None and feat_names != expected_feature_names:
        raise ValueError("Feature names/ordering mismatch against expected schema")

    if expected_labels is not None and set(manifest.class_labels) != set(expected_labels):
        raise ValueError("Class labels mismatch against expected taxonomy")

    with np.load(artifact_dir / "network_parameters.npz", allow_pickle=False) as npz:
        mean = np.asarray(npz["scaler_mean"], dtype=np.float64)
        scale = np.asarray(npz["scaler_scale"], dtype=np.float64)
        coefs: list[np.ndarray] = []
        intercepts: list[np.ndarray] = []
        idx = 0
        while f"coef_{idx}" in npz:
            coefs.append(np.asarray(npz[f"coef_{idx}"], dtype=np.float64))
            intercepts.append(np.asarray(npz[f"intercept_{idx}"], dtype=np.float64))
            idx += 1

    model = _load_checked_joblib(artifact_dir, manifest)
    if not isinstance(model, MLPClassifier):
        raise TypeError(f"Expected MLPClassifier, got {type(model).__name__}")

    return LoadedMLPArtifact(
        model=model,
        manifest=manifest,
        feature_names=feat_names,
        class_labels=manifest.class_labels,
        scaler_mean=mean,
        scaler_scale=scale,
        coefs=coefs,
        intercepts=intercepts,
    )
