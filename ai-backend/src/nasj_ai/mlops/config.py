"""Typed MLOps tracking, artifact policy, and metric convention definitions."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from nasj_ai.schemas.common import Identifier, StrictModel

EXPERIMENTS: dict[str, str] = {
    "activity_recognition": "nasj/wellness/activity-recognition",
    "anomaly_detection": "nasj/wellness/anomaly-detection",
    "sensor_quality": "nasj/wellness/sensor-quality",
    "operational_classification": "nasj/business/operational-classification",
    "smoke_tests": "nasj/mlops/smoke-tests",
}

ACTIVITY_METRICS: tuple[str, ...] = (
    "macro_f1",
    "balanced_accuracy",
    "accuracy",
    "per_class_precision",
    "per_class_recall",
    "per_class_f1",
    "unknown_rate",
    "inference_latency_ms",
    "model_size_bytes",
)

ANOMALY_METRICS: tuple[str, ...] = (
    "precision",
    "recall",
    "f1",
    "pr_auc",
    "false_positive_rate",
    "event_detection_recall",
    "detection_delay_seconds",
    "missing_data_coverage",
    "inference_latency_ms",
)

SIGNAL_QUALITY_METRICS: tuple[str, ...] = (
    "hr_mae_bpm",
    "hr_rmse_bpm",
    "hr_median_absolute_error_bpm",
    "valid_estimation_coverage",
    "low_motion_mae_bpm",
    "high_motion_mae_bpm",
)

_SECRET_SUBSTRINGS = ("key", "token", "secret", "password", "credential", "auth")


def is_secret_key(name: str) -> bool:
    """Return True if a key name looks like a secret or credential."""
    lowered = name.lower()
    return any(tok in lowered for tok in _SECRET_SUBSTRINGS)


class ArtifactLoggingPolicy(StrictModel):
    """Controls what may be logged as MLflow artifacts."""

    log_configs: bool = True
    log_evaluation_reports: bool = True
    allow_raw_dataset_upload: Literal[False] = False
    allow_pii_or_secrets: Literal[False] = False


class DatasetReference(StrictModel):
    """Reference to an approved local dataset release."""

    release_path: str = Field(min_length=1, max_length=256)
    dataset_name: Identifier
    dataset_version: str = Field(min_length=1, max_length=32)
    selected_features: list[str] = Field(min_length=1)
    label_taxonomy: str = Field(min_length=1, max_length=64)


class TrackingConfig(StrictModel):
    """Configuration for a tracked MLflow experiment run."""

    tracking_uri: str = Field(default="http://127.0.0.1:5000", min_length=5, max_length=256)
    experiment_name: str = Field(min_length=1, max_length=128)
    run_name: str = Field(min_length=1, max_length=128)
    model_domain: Literal[
        "wellness_activity",
        "wellness_anomaly",
        "wellness_sensor_quality",
        "business_operational",
        "mlops_smoke",
    ]
    environment: Literal["development", "test", "staging"] = "development"
    seed: int = Field(default=42, ge=0)
    purpose: str = Field(min_length=1, max_length=256)
    source_revision: str | None = Field(default=None, min_length=7, max_length=64)
    artifact_policy: ArtifactLoggingPolicy = Field(default_factory=ArtifactLoggingPolicy)
    dataset_refs: list[DatasetReference] = Field(default_factory=list)

    @field_validator("tracking_uri")
    @classmethod
    def validate_tracking_uri(cls, value: str) -> str:
        allowed_prefixes = ("http://127.0.0.1:", "http://localhost:", "file://")
        if not value.startswith(allowed_prefixes):
            raise ValueError(
                "tracking_uri must target localhost/127.0.0.1 or a local file:// store in Phase 2"
            )
        return value


class MLopsSettings(BaseSettings):
    """Environment-variable overrides for MLflow tracking."""

    model_config = SettingsConfigDict(
        env_prefix="NASJ_MLOPS_",
        extra="ignore",
        hide_input_in_errors=True,
    )

    tracking_uri: str = "http://127.0.0.1:5000"
    experiment_name: str = EXPERIMENTS["smoke_tests"]
    environment: Literal["development", "test", "staging"] = "development"


def load_tracking_config(
    path: Path,
    *,
    settings: MLopsSettings | None = None,
) -> TrackingConfig:
    """Load TrackingConfig from YAML and apply NASJ_MLOPS_* environment overrides."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    if settings is not None:
        raw["tracking_uri"] = settings.tracking_uri
        raw["environment"] = settings.environment
    return TrackingConfig.model_validate(raw)


def tracking_config_sha256(cfg: TrackingConfig) -> str:
    """Deterministic SHA-256 checksum of a TrackingConfig."""
    canonical = json.dumps(cfg.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
