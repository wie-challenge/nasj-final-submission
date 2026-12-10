"""Versioned data contracts and PyArrow schema for synthetic physiological time series."""

from __future__ import annotations

from typing import Literal, Self

import pyarrow as pa
from pydantic import Field, model_validator

from nasj_ai.schemas.common import Identifier, StrictModel
from nasj_ai.wellness.contracts.common import (
    SCHEMA_VERSION,
    AnomalyCategory,
    AnomalyLabel,
    DataProvenance,
    SignalQualityStatus,
    VersionStr,
    ensure_finite,
)

# GSR hardware units are not established in the hardware spec; use explicit arbitrary units.
PHYSIOLOGICAL_UNITS: dict[str, str] = {
    "heart_rate_bpm": "bpm",
    "motion_energy": "g_rms_deviation",
    "gsr_raw": "arb_unit",
    "timestamp": "ms",
    "sampling_frequency": "Hz",
}

PHYSIOLOGICAL_FEATURE_COLUMNS: tuple[str, ...] = (
    "timestamp_ms",
    "heart_rate_bpm",
    "motion_energy",
    "gsr_raw",
    "hr_available",
    "motion_available",
    "gsr_available",
    "signal_quality",
)

PHYSIOLOGICAL_ANNOTATION_COLUMNS: tuple[str, ...] = (
    "scenario_id",
    "anomaly_label",
    "anomaly_category",
    "is_anomaly",
)

PHYSIOLOGICAL_COLUMNS: tuple[str, ...] = (
    "schema_version",
    "participant_id",
    "session_id",
    "sample_index",
    "timestamp_ms",
    "sampling_frequency_hz",
    "heart_rate_bpm",
    "motion_energy",
    "gsr_raw",
    "signal_quality",
    "hr_available",
    "motion_available",
    "gsr_available",
    "scenario_id",
    "anomaly_label",
    "anomaly_category",
    "is_anomaly",
    "data_provenance",
    "generator_version",
)

PHYSIOLOGICAL_ARROW_SCHEMA = pa.schema(
    [
        pa.field("schema_version", pa.string(), nullable=False),
        pa.field("participant_id", pa.string(), nullable=False),
        pa.field("session_id", pa.string(), nullable=False),
        pa.field("sample_index", pa.int64(), nullable=False),
        pa.field("timestamp_ms", pa.int64(), nullable=False),
        pa.field("sampling_frequency_hz", pa.float64(), nullable=False),
        pa.field("heart_rate_bpm", pa.float64(), nullable=True),
        pa.field("motion_energy", pa.float64(), nullable=True),
        pa.field("gsr_raw", pa.float64(), nullable=True),
        pa.field("signal_quality", pa.string(), nullable=False),
        pa.field("hr_available", pa.bool_(), nullable=False),
        pa.field("motion_available", pa.bool_(), nullable=False),
        pa.field("gsr_available", pa.bool_(), nullable=False),
        pa.field("scenario_id", pa.string(), nullable=False),
        pa.field("anomaly_label", pa.string(), nullable=False),
        pa.field("anomaly_category", pa.string(), nullable=False),
        pa.field("is_anomaly", pa.bool_(), nullable=False),
        pa.field("data_provenance", pa.string(), nullable=False),
        pa.field("generator_version", pa.string(), nullable=False),
    ],
    metadata={
        b"schema_version": SCHEMA_VERSION.encode("utf-8"),
        b"data_provenance": b"synthetic",
        b"units_heart_rate_bpm": b"bpm",
        b"units_motion_energy": b"g_rms_deviation",
        b"units_gsr_raw": b"arb_unit",
        b"units_timestamp": b"ms",
        b"units_sampling_frequency": b"Hz",
    },
)


class PhysiologicalSample(StrictModel):
    """Single physiological time-series sample with explicit availability and annotations."""

    schema_version: Literal["1.0.0"] = SCHEMA_VERSION
    participant_id: Identifier
    session_id: Identifier
    sample_index: int = Field(ge=0)
    timestamp_ms: int = Field(ge=0)
    sampling_frequency_hz: float = Field(gt=0.0, le=100.0)
    heart_rate_bpm: float | None = None
    motion_energy: float | None = None
    gsr_raw: float | None = None
    signal_quality: SignalQualityStatus = "valid"
    hr_available: bool = True
    motion_available: bool = True
    gsr_available: bool = False
    scenario_id: Identifier
    anomaly_label: AnomalyLabel = "normal"
    anomaly_category: AnomalyCategory = "none"
    is_anomaly: bool = False
    data_provenance: DataProvenance = "synthetic"
    generator_version: VersionStr

    @model_validator(mode="after")
    def validate_measurements_and_annotations(self) -> Self:
        ensure_finite(self.sampling_frequency_hz, "sampling_frequency_hz")
        ensure_finite(self.heart_rate_bpm, "heart_rate_bpm")
        ensure_finite(self.motion_energy, "motion_energy")
        ensure_finite(self.gsr_raw, "gsr_raw")

        if self.heart_rate_bpm is not None and not (0.0 < self.heart_rate_bpm <= 260.0):
            raise ValueError("heart_rate_bpm must be in (0, 260]")
        if self.motion_energy is not None and self.motion_energy < 0.0:
            raise ValueError("motion_energy must be >= 0")

        self._check_channel(
            "hr_available", self.hr_available, "heart_rate_bpm", self.heart_rate_bpm
        )
        self._check_channel(
            "motion_available", self.motion_available, "motion_energy", self.motion_energy
        )
        self._check_channel("gsr_available", self.gsr_available, "gsr_raw", self.gsr_raw)

        if self.anomaly_label == "normal":
            if self.is_anomaly or self.anomaly_category != "none":
                raise ValueError("normal samples must have is_anomaly=False and category='none'")
        elif self.anomaly_category == "none":
            raise ValueError("non-normal anomaly_label requires a non-'none' anomaly_category")

        if self.anomaly_category == "numerical_anomaly" and not self.is_anomaly:
            raise ValueError("numerical_anomaly category requires is_anomaly=True")

        return self

    def _check_channel(
        self,
        avail_name: str,
        available: bool,
        value_name: str,
        value: float | None,
    ) -> None:
        if not available and value is not None:
            raise ValueError(f"{value_name} must be None when {avail_name}=False")
        if available and self.signal_quality not in ("missing", "disconnected") and value is None:
            raise ValueError(
                f"{value_name} must be present when {avail_name}=True and "
                f"signal_quality={self.signal_quality}"
            )


PHYSIOLOGICAL_RESEARCH_FEATURE_COLUMNS: tuple[str, ...] = (
    "timestamp_ms",
    "heart_rate_est_bpm",
    "motion_energy",
    "eda_us",
    "ppg_bvp_rms",
    "hr_est_available",
    "motion_available",
    "eda_available",
    "signal_quality",
)

PHYSIOLOGICAL_RESEARCH_ANNOTATION_COLUMNS: tuple[str, ...] = (
    "participant_id",
    "session_id",
    "sequence_id",
    "source_sequence_id",
    "reference_hr_bpm",
    "activity_code",
    "is_synthetic_modification",
    "anomaly_label",
    "anomaly_category",
    "is_anomaly",
    "injection_type",
    "injection_seed",
)

PHYSIOLOGICAL_RESEARCH_COLUMNS: tuple[str, ...] = (
    "schema_version",
    "participant_id",
    "session_id",
    "sequence_id",
    "source_sequence_id",
    "sample_index",
    "timestamp_ms",
    "sampling_frequency_hz",
    "heart_rate_est_bpm",
    "motion_energy",
    "eda_us",
    "ppg_bvp_rms",
    "hr_est_available",
    "motion_available",
    "eda_available",
    "signal_quality",
    "reference_hr_bpm",
    "activity_code",
    "is_synthetic_modification",
    "anomaly_label",
    "anomaly_category",
    "is_anomaly",
    "injection_type",
    "injection_seed",
    "split",
    "data_provenance",
)

PHYSIOLOGICAL_RESEARCH_ARROW_SCHEMA = pa.schema(
    [
        pa.field("schema_version", pa.string(), nullable=False),
        pa.field("participant_id", pa.string(), nullable=False),
        pa.field("session_id", pa.string(), nullable=False),
        pa.field("sequence_id", pa.string(), nullable=False),
        pa.field("source_sequence_id", pa.string(), nullable=False),
        pa.field("sample_index", pa.int64(), nullable=False),
        pa.field("timestamp_ms", pa.int64(), nullable=False),
        pa.field("sampling_frequency_hz", pa.float64(), nullable=False),
        pa.field("heart_rate_est_bpm", pa.float64(), nullable=True),
        pa.field("motion_energy", pa.float64(), nullable=True),
        pa.field("eda_us", pa.float64(), nullable=True),
        pa.field("ppg_bvp_rms", pa.float64(), nullable=True),
        pa.field("hr_est_available", pa.bool_(), nullable=False),
        pa.field("motion_available", pa.bool_(), nullable=False),
        pa.field("eda_available", pa.bool_(), nullable=False),
        pa.field("signal_quality", pa.string(), nullable=False),
        pa.field("reference_hr_bpm", pa.float64(), nullable=True),
        pa.field("activity_code", pa.int32(), nullable=True),
        pa.field("is_synthetic_modification", pa.bool_(), nullable=False),
        pa.field("anomaly_label", pa.string(), nullable=False),
        pa.field("anomaly_category", pa.string(), nullable=False),
        pa.field("is_anomaly", pa.bool_(), nullable=False),
        pa.field("injection_type", pa.string(), nullable=True),
        pa.field("injection_seed", pa.int64(), nullable=True),
        pa.field("split", pa.string(), nullable=False),
        pa.field("data_provenance", pa.string(), nullable=False),
    ],
    metadata={
        b"schema_version": SCHEMA_VERSION.encode("utf-8"),
        b"units_heart_rate_est_bpm": b"bpm",
        b"units_reference_hr_bpm": b"bpm",
        b"units_motion_energy": b"g_rms_deviation",
        b"units_eda_us": b"microsiemens",
        b"units_timestamp": b"ms",
        b"units_sampling_frequency": b"Hz",
    },
)
