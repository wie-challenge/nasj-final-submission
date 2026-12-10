"""Shared types, units, provenance, and validation helpers for wellness contracts."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, field_validator

from nasj_ai.schemas.common import Identifier, StrictModel

SCHEMA_VERSION: Literal["1.0.0"] = "1.0.0"
SUPPORTED_SCHEMA_VERSIONS: tuple[str, ...] = ("1.0.0",)

# Phase 1 supports synthetic fixtures and reviewed public research datasets.
# "nasj_consented" is reserved for future consented data collection and is not enabled yet.
DataProvenance = Literal["synthetic", "public_research"]
RESERVED_PROVENANCE_TYPES: tuple[str, ...] = ("nasj_consented",)

ActivityLabel = Literal["working", "walking", "resting", "unknown"]
SUPPORTED_ACTIVITY_LABELS: tuple[ActivityLabel, ...] = (
    "working",
    "walking",
    "resting",
    "unknown",
)

# Explicit development taxonomy for public activity datasets (never conflated with artisan work).
DevelopmentActivityLabel = Literal[
    "walking",
    "manual_work_proxy",
    "stationary_proxy",
    "other",
]
SUPPORTED_DEVELOPMENT_LABELS: tuple[DevelopmentActivityLabel, ...] = (
    "walking",
    "manual_work_proxy",
    "stationary_proxy",
    "other",
)

# Model predictions must never be stored as ground-truth labels.
LabelSource = Literal["synthetic_ground_truth", "verified_human", "public_dataset", "unlabeled"]

SensorQualityStatus = Literal[
    "valid",
    "noisy",
    "motion_artifact",
    "out_of_range",
    "missing",
    "disconnected",
]

SignalQualityStatus = Literal[
    "valid",
    "noisy",
    "motion_artifact",
    "flatline",
    "missing",
    "disconnected",
]

AnomalyLabel = Literal[
    "normal",
    "gradual_drift",
    "sudden_change",
    "sustained_change",
    "isolated_spike",
    "missing_interval",
    "sensor_disconnection",
    "flatline",
    "motion_artifact",
]

AnomalyCategory = Literal[
    "none",
    "numerical_anomaly",
    "sensor_artifact",
    "missing_data",
]

VersionStr = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^v?\d+\.\d+\.\d+$")]
Sha256Hex = Annotated[str, Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")]


def ensure_finite(value: float | None, field_name: str) -> float | None:
    """Reject NaN and +/-Inf while preserving explicit None for unavailable channels."""
    if value is not None and not math.isfinite(value):
        raise ValueError(f"{field_name} must be finite")
    return value


def validate_namespaced_participant_id(participant_id: str, expected_prefix: str) -> str:
    """Ensure participant IDs are namespaced by their source dataset."""
    if not participant_id.startswith(f"{expected_prefix}_"):
        raise ValueError(
            f"participant_id '{participant_id}' must be namespaced with '{expected_prefix}_'"
        )
    return participant_id


class PublicSourceMetadata(StrictModel):
    """Required provenance metadata for imported public research datasets."""

    dataset_name: Identifier
    original_source_id: str = Field(min_length=1, max_length=128)
    official_url: str = Field(min_length=10, max_length=512)
    doi: str | None = Field(default=None, min_length=5, max_length=128)
    dataset_release: str = Field(min_length=1, max_length=64)
    license: str = Field(min_length=1, max_length=128)
    attribution: str = Field(min_length=1, max_length=512)
    archive_filename: str = Field(min_length=1, max_length=256)
    archive_sha256: Sha256Hex
    archive_size_bytes: int = Field(ge=1)
    downloaded_at: datetime | None = None
    adapter_version: VersionStr
    transformation_history: list[str] = Field(min_length=1)
    original_units: dict[str, str]
    normalized_units: dict[str, str]
    original_activity_labels: list[str] = Field(default_factory=list)
    reviewed_mapped_labels: dict[str, str] = Field(default_factory=dict)

    @field_validator("official_url")
    @classmethod
    def url_must_be_https(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("official_url must use https://")
        return value
