"""Versioned data contracts and PyArrow schema for synthetic IMU activity data."""

from __future__ import annotations

from typing import Literal, Self

import pyarrow as pa
from pydantic import Field, model_validator

from nasj_ai.schemas.common import Identifier, StrictModel
from nasj_ai.wellness.contracts.common import (
    SCHEMA_VERSION,
    ActivityLabel,
    DataProvenance,
    DevelopmentActivityLabel,
    LabelSource,
    SensorQualityStatus,
    VersionStr,
    ensure_finite,
)

IMU_UNITS: dict[str, str] = {
    "acceleration": "g",
    "angular_velocity": "deg/s",
    "timestamp": "ms",
    "sampling_frequency": "Hz",
}

IMU_COLUMNS: tuple[str, ...] = (
    "schema_version",
    "participant_id",
    "session_id",
    "device_id",
    "sample_index",
    "timestamp_ms",
    "accel_x_g",
    "accel_y_g",
    "accel_z_g",
    "gyro_x_dps",
    "gyro_y_dps",
    "gyro_z_dps",
    "sampling_frequency_hz",
    "activity_label",
    "label_source",
    "sensor_quality",
    "data_provenance",
    "scenario_id",
    "generator_version",
)

IMU_ARROW_SCHEMA = pa.schema(
    [
        pa.field("schema_version", pa.string(), nullable=False),
        pa.field("participant_id", pa.string(), nullable=False),
        pa.field("session_id", pa.string(), nullable=False),
        pa.field("device_id", pa.string(), nullable=False),
        pa.field("sample_index", pa.int64(), nullable=False),
        pa.field("timestamp_ms", pa.int64(), nullable=False),
        pa.field("accel_x_g", pa.float64(), nullable=True),
        pa.field("accel_y_g", pa.float64(), nullable=True),
        pa.field("accel_z_g", pa.float64(), nullable=True),
        pa.field("gyro_x_dps", pa.float64(), nullable=True),
        pa.field("gyro_y_dps", pa.float64(), nullable=True),
        pa.field("gyro_z_dps", pa.float64(), nullable=True),
        pa.field("sampling_frequency_hz", pa.float64(), nullable=False),
        pa.field("activity_label", pa.string(), nullable=False),
        pa.field("label_source", pa.string(), nullable=False),
        pa.field("sensor_quality", pa.string(), nullable=False),
        pa.field("data_provenance", pa.string(), nullable=False),
        pa.field("scenario_id", pa.string(), nullable=False),
        pa.field("generator_version", pa.string(), nullable=False),
    ],
    metadata={
        b"schema_version": SCHEMA_VERSION.encode("utf-8"),
        b"data_provenance": b"synthetic",
        b"units_acceleration": b"g",
        b"units_angular_velocity": b"deg/s",
        b"units_timestamp": b"ms",
        b"units_sampling_frequency": b"Hz",
    },
)


class IMUSample(StrictModel):
    """Single 6-axis IMU sample with explicit units, quality status, and provenance."""

    schema_version: Literal["1.0.0"] = SCHEMA_VERSION
    participant_id: Identifier
    session_id: Identifier
    device_id: Identifier
    sample_index: int = Field(ge=0)
    timestamp_ms: int = Field(ge=0)
    accel_x_g: float | None = None
    accel_y_g: float | None = None
    accel_z_g: float | None = None
    gyro_x_dps: float | None = None
    gyro_y_dps: float | None = None
    gyro_z_dps: float | None = None
    sampling_frequency_hz: float = Field(gt=0.0, le=1000.0)
    activity_label: ActivityLabel
    label_source: LabelSource = "synthetic_ground_truth"
    sensor_quality: SensorQualityStatus = "valid"
    data_provenance: DataProvenance = "synthetic"
    scenario_id: Identifier
    generator_version: VersionStr

    @model_validator(mode="after")
    def validate_channels_and_finiteness(self) -> Self:
        ensure_finite(self.sampling_frequency_hz, "sampling_frequency_hz")
        channels = {
            "accel_x_g": self.accel_x_g,
            "accel_y_g": self.accel_y_g,
            "accel_z_g": self.accel_z_g,
            "gyro_x_dps": self.gyro_x_dps,
            "gyro_y_dps": self.gyro_y_dps,
            "gyro_z_dps": self.gyro_z_dps,
        }
        for name, value in channels.items():
            ensure_finite(value, name)

        if self.sensor_quality not in ("missing", "disconnected"):
            missing = [name for name, value in channels.items() if value is None]
            if missing:
                raise ValueError(
                    f"Channels {missing} must be present when sensor_quality={self.sensor_quality}"
                )
        return self


MOTION_WINDOW_COLUMNS: tuple[str, ...] = (
    "schema_version",
    "window_id",
    "participant_id",
    "source_segment_id",
    "start_timestamp_ms",
    "end_timestamp_ms",
    "sampling_frequency_hz",
    "original_activity_label",
    "mapped_activity_label",
    "channels_available",
    "valid_sample_ratio",
    "imputed_sample_ratio",
    "signal_quality",
    "split",
    "data_provenance",
    "preprocessing_version",
    "accel_x_g",
    "accel_y_g",
    "accel_z_g",
    "gyro_x_dps",
    "gyro_y_dps",
    "gyro_z_dps",
)

MOTION_WINDOW_ARROW_SCHEMA = pa.schema(
    [
        pa.field("schema_version", pa.string(), nullable=False),
        pa.field("window_id", pa.string(), nullable=False),
        pa.field("participant_id", pa.string(), nullable=False),
        pa.field("source_segment_id", pa.string(), nullable=False),
        pa.field("start_timestamp_ms", pa.int64(), nullable=False),
        pa.field("end_timestamp_ms", pa.int64(), nullable=False),
        pa.field("sampling_frequency_hz", pa.float64(), nullable=False),
        pa.field("original_activity_label", pa.string(), nullable=False),
        pa.field("mapped_activity_label", pa.string(), nullable=False),
        pa.field("channels_available", pa.list_(pa.string()), nullable=False),
        pa.field("valid_sample_ratio", pa.float64(), nullable=False),
        pa.field("imputed_sample_ratio", pa.float64(), nullable=False),
        pa.field("signal_quality", pa.string(), nullable=False),
        pa.field("split", pa.string(), nullable=False),
        pa.field("data_provenance", pa.string(), nullable=False),
        pa.field("preprocessing_version", pa.string(), nullable=False),
        pa.field("accel_x_g", pa.list_(pa.float64()), nullable=False),
        pa.field("accel_y_g", pa.list_(pa.float64()), nullable=False),
        pa.field("accel_z_g", pa.list_(pa.float64()), nullable=False),
        pa.field("gyro_x_dps", pa.list_(pa.float64()), nullable=True),
        pa.field("gyro_y_dps", pa.list_(pa.float64()), nullable=True),
        pa.field("gyro_z_dps", pa.list_(pa.float64()), nullable=True),
    ],
    metadata={
        b"schema_version": SCHEMA_VERSION.encode("utf-8"),
        b"units_acceleration": b"g",
        b"units_angular_velocity": b"deg/s",
        b"units_timestamp": b"ms",
        b"units_sampling_frequency": b"Hz",
    },
)


class MotionWindow(StrictModel):
    """Fixed-length motion window for activity classification development."""

    schema_version: Literal["1.0.0"] = SCHEMA_VERSION
    window_id: Identifier
    participant_id: Identifier
    source_segment_id: Identifier
    start_timestamp_ms: int = Field(ge=0)
    end_timestamp_ms: int = Field(gt=0)
    sampling_frequency_hz: float = Field(gt=0.0, le=1000.0)
    original_activity_label: str = Field(min_length=1, max_length=64)
    mapped_activity_label: DevelopmentActivityLabel | ActivityLabel
    channels_available: list[str] = Field(min_length=3)
    valid_sample_ratio: float = Field(ge=0.0, le=1.0)
    imputed_sample_ratio: float = Field(ge=0.0, le=1.0)
    signal_quality: SensorQualityStatus
    split: Literal["train", "validation", "test"]
    data_provenance: DataProvenance
    preprocessing_version: VersionStr
    accel_x_g: list[float] = Field(min_length=1)
    accel_y_g: list[float] = Field(min_length=1)
    accel_z_g: list[float] = Field(min_length=1)
    gyro_x_dps: list[float] | None = None
    gyro_y_dps: list[float] | None = None
    gyro_z_dps: list[float] | None = None

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        if self.end_timestamp_ms <= self.start_timestamp_ms:
            raise ValueError("end_timestamp_ms must be > start_timestamp_ms")
        n = len(self.accel_x_g)
        if len(self.accel_y_g) != n or len(self.accel_z_g) != n:
            raise ValueError("Accelerometer channels must have equal length")
        gyro = (self.gyro_x_dps, self.gyro_y_dps, self.gyro_z_dps)
        if any(ch is not None for ch in gyro):
            if any(ch is None or len(ch) != n for ch in gyro):
                raise ValueError("All 3 gyroscope channels must be present and match accel length")
        for ch_name, ch in (
            ("accel_x_g", self.accel_x_g),
            ("accel_y_g", self.accel_y_g),
            ("accel_z_g", self.accel_z_g),
            ("gyro_x_dps", self.gyro_x_dps),
            ("gyro_y_dps", self.gyro_y_dps),
            ("gyro_z_dps", self.gyro_z_dps),
        ):
            if ch is not None:
                for val in ch:
                    ensure_finite(val, ch_name)
        return self
