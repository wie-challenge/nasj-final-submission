import math
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from nasj_ai.wellness.contracts import (
    IMU_ARROW_SCHEMA,
    IMU_COLUMNS,
    PHYSIOLOGICAL_ANNOTATION_COLUMNS,
    PHYSIOLOGICAL_ARROW_SCHEMA,
    PHYSIOLOGICAL_COLUMNS,
    PHYSIOLOGICAL_FEATURE_COLUMNS,
    SCHEMA_VERSION,
    DatasetManifest,
    IMUSample,
    PhysiologicalSample,
    SplitMetadata,
)


def _valid_imu_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "participant_id": "synth_p001",
        "session_id": "sess_0001",
        "device_id": "sim_wrist_01",
        "sample_index": 0,
        "timestamp_ms": 0,
        "accel_x_g": 0.0,
        "accel_y_g": 0.0,
        "accel_z_g": 1.0,
        "gyro_x_dps": 0.0,
        "gyro_y_dps": 0.0,
        "gyro_z_dps": 0.0,
        "sampling_frequency_hz": 25.0,
        "activity_label": "resting",
        "label_source": "synthetic_ground_truth",
        "sensor_quality": "valid",
        "data_provenance": "synthetic",
        "scenario_id": "baseline_rest",
        "generator_version": "0.1.0",
    }
    payload.update(overrides)
    return payload


def _valid_physio_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "participant_id": "synth_p001",
        "session_id": "phys_0001",
        "sample_index": 0,
        "timestamp_ms": 0,
        "sampling_frequency_hz": 1.0,
        "heart_rate_bpm": 72.5,
        "motion_energy": 0.02,
        "gsr_raw": None,
        "signal_quality": "valid",
        "hr_available": True,
        "motion_available": True,
        "gsr_available": False,
        "scenario_id": "normal_variation",
        "anomaly_label": "normal",
        "anomaly_category": "none",
        "is_anomaly": False,
        "data_provenance": "synthetic",
        "generator_version": "0.1.0",
    }
    payload.update(overrides)
    return payload


def test_imu_sample_valid_and_arrow_schema_alignment() -> None:
    sample = IMUSample(**_valid_imu_payload())
    assert sample.activity_label == "resting"
    assert sample.data_provenance == "synthetic"
    assert tuple(IMU_ARROW_SCHEMA.names) == IMU_COLUMNS


def test_imu_sample_allows_none_channels_when_missing_or_disconnected() -> None:
    sample = IMUSample(
        **_valid_imu_payload(
            accel_x_g=None,
            accel_y_g=None,
            accel_z_g=None,
            gyro_x_dps=None,
            gyro_y_dps=None,
            gyro_z_dps=None,
            sensor_quality="disconnected",
            activity_label="unknown",
        )
    )
    assert sample.accel_x_g is None
    assert sample.sensor_quality == "disconnected"


@pytest.mark.parametrize("bad_value", [math.nan, math.inf, -math.inf])
def test_imu_sample_rejects_nonfinite_readings(bad_value: float) -> None:
    with pytest.raises(ValidationError):
        IMUSample(**_valid_imu_payload(accel_x_g=bad_value))
    with pytest.raises(ValidationError):
        IMUSample(**_valid_imu_payload(gyro_z_dps=bad_value))


@pytest.mark.parametrize(
    "overrides",
    [
        {"activity_label": "sleeping"},
        {"schema_version": "2.0.0"},
        {"timestamp_ms": -1},
        {"sample_index": -5},
        {"sampling_frequency_hz": 0.0},
        {"data_provenance": "real_artisan"},
        {"label_source": "model_prediction"},
        {"unknown_extra_field": 123},
        {"accel_z_g": None, "sensor_quality": "valid"},
    ],
)
def test_imu_sample_rejects_invalid_inputs(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        IMUSample(**_valid_imu_payload(**overrides))


def test_imu_sample_rejects_missing_required_field() -> None:
    payload = _valid_imu_payload()
    del payload["participant_id"]
    with pytest.raises(ValidationError):
        IMUSample(**payload)


def test_physiological_sample_valid_and_feature_separation() -> None:
    sample = PhysiologicalSample(**_valid_physio_payload(gsr_available=True, gsr_raw=0.45))
    assert sample.gsr_raw == 0.45
    assert tuple(PHYSIOLOGICAL_ARROW_SCHEMA.names) == PHYSIOLOGICAL_COLUMNS
    assert set(PHYSIOLOGICAL_FEATURE_COLUMNS).isdisjoint(set(PHYSIOLOGICAL_ANNOTATION_COLUMNS))


@pytest.mark.parametrize("bad_value", [math.nan, math.inf, -math.inf])
def test_physiological_sample_rejects_nonfinite_readings(bad_value: float) -> None:
    with pytest.raises(ValidationError):
        PhysiologicalSample(**_valid_physio_payload(heart_rate_bpm=bad_value))


@pytest.mark.parametrize(
    "overrides",
    [
        {"heart_rate_bpm": 0.0},
        {"heart_rate_bpm": 300.0},
        {"motion_energy": -0.1},
        {"gsr_available": False, "gsr_raw": 0.5},
        {"hr_available": True, "heart_rate_bpm": None, "signal_quality": "valid"},
        {"anomaly_label": "normal", "is_anomaly": True},
        {"anomaly_label": "isolated_spike", "anomaly_category": "none", "is_anomaly": True},
        {"schema_version": "0.9.0"},
        {"timestamp_ms": -10},
        {"data_provenance": "clinical"},
    ],
)
def test_physiological_sample_rejects_invalid_inputs(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PhysiologicalSample(**_valid_physio_payload(**overrides))


def test_dataset_manifest_valid_and_consistency_checks() -> None:
    checksum = "a" * 64
    split = SplitMetadata(
        filename="train.parquet",
        num_records=100,
        num_sessions=2,
        participant_ids=["synth_p001"],
        label_distribution={"working": 50, "resting": 50},
        sha256=checksum,
    )
    manifest = DatasetManifest(
        dataset_name="nasj_imu_activity",
        dataset_version="v0.1.0",
        created_at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
        generator_version="0.1.0",
        generator_seed=42,
        config_checksum="b" * 64,
        sampling_config={"sampling_frequency_hz": 25.0},
        num_sessions=2,
        num_records=100,
        label_distribution={"working": 50, "resting": 50},
        scenario_distribution={"craft_weaving": 100},
        splits={"train": split},
        file_checksums={"train.parquet": checksum},
        known_limitations=["Synthetic data only; physical hardware validation pending."],
    )
    assert manifest.data_origin == "synthetic"

    with pytest.raises(ValidationError):
        DatasetManifest(
            dataset_name="nasj_imu_activity",
            dataset_version="v0.1.0",
            created_at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
            generator_version="0.1.0",
            generator_seed=42,
            config_checksum="b" * 64,
            sampling_config={"sampling_frequency_hz": 25.0},
            num_sessions=2,
            num_records=999,  # Mismatch with split total
            label_distribution={"working": 50, "resting": 50},
            scenario_distribution={"craft_weaving": 100},
            splits={"train": split},
            file_checksums={"train.parquet": checksum},
            known_limitations=["Synthetic data only."],
        )
