from __future__ import annotations

import asyncio

import numpy as np
import pytest

from nasj_ai.wellness.anomaly.execution_modes import score_causally, score_periodically
from nasj_ai.wellness.anomaly.imu_baselines import (
    ewma_residual,
    robust_multivariate_distance,
    rolling_mad,
    rolling_zscore,
)
from nasj_ai.wellness.anomaly.imu_features import (
    IMU_FEATURE_NAMES,
    IMU_FEATURE_SCHEMA_VERSION,
    extract_imu_feature_window,
)
from nasj_ai.wellness.compatibility import (
    KUMO_NUMERIC,
    KumoDeviceCapabilities,
    KumoInputConfiguration,
    KumoModelCapabilities,
    assess_compatibility,
)
from nasj_ai.wellness.datasets.generators.imu_anomalies import (
    inject_motion_anomaly,
    inject_sensor_fault,
)
from nasj_ai.wellness.worker_prototype import (
    BackpressureError,
    MotionAnomalyWorkerPrototype,
    MotionFeatureObservation,
)


def _input(
    schema: str, features: tuple[str, ...], units: tuple[str, ...], source: tuple[str, ...]
) -> KumoInputConfiguration:
    return KumoInputConfiguration(
        feature_schema_version=schema,
        feature_channels=features,
        units=units,
        source_sensor_channels=source,
        sampling_frequency_hz=1.0,
        dataset_name="fixture",
    )


def test_motion_energy_eda_is_compatible_with_evaluated_configuration_but_not_device() -> None:
    result = assess_compatibility(
        KUMO_NUMERIC,
        _input(
            "ppg-dalia-motion-eda/1.0.0",
            ("motion_energy", "eda_us"),
            ("g_rms_deviation", "uS"),
            ("accel", "eda"),
        ),
        KumoDeviceCapabilities("nasj-bracelet", ("accel", "gyro")),
        dataset_has_independent_anomaly_labels=True,
    )
    assert result.architecture_compatible
    assert result.input_configuration_compatible
    assert not result.device_compatible
    assert not result.operationally_qualified


def test_imu_only_numeric_schema_is_input_compatible_not_qualified() -> None:
    result = assess_compatibility(
        KUMO_NUMERIC,
        _input(
            IMU_FEATURE_SCHEMA_VERSION,
            IMU_FEATURE_NAMES,
            (
                "g",
                "g",
                "g",
                "g",
                "deg/s",
                "deg/s",
                "deg/s",
                "g/s",
                "deg/s^2",
                "g",
                "fraction",
                "g^2",
            ),
            ("accel", "gyro"),
        ),
        KumoDeviceCapabilities("nasj-bracelet-prototype", ("accel", "gyro")),
        dataset_has_independent_anomaly_labels=False,
        supported_feature_schemas=(IMU_FEATURE_SCHEMA_VERSION,),
        expected_units=(
            "g",
            "g",
            "g",
            "g",
            "deg/s",
            "deg/s",
            "deg/s",
            "g/s",
            "deg/s^2",
            "g",
            "fraction",
            "g^2",
        ),
    )
    assert result.architecture_compatible
    assert result.input_configuration_compatible
    assert result.device_compatible
    assert not result.dataset_compatible
    assert not result.operationally_qualified


def test_missing_required_channels_fails_architecture_compatibility() -> None:
    model = KumoModelCapabilities("test", 1, 4, required_channels=("eda_us",))
    result = assess_compatibility(
        model,
        _input("imu-motion-anomaly/1.0.0", ("motion_energy",), ("g",), ("accel",)),
        KumoDeviceCapabilities("imu", ("accel", "gyro")),
        dataset_has_independent_anomaly_labels=True,
    )
    assert not result.architecture_compatible


@pytest.mark.parametrize(
    ("schema", "units"),
    [("unsupported/9.9.9", ("g",)), (IMU_FEATURE_SCHEMA_VERSION, ("m/s^2",))],
)
def test_unsupported_schema_and_incorrect_units_are_rejected(
    schema: str, units: tuple[str, ...]
) -> None:
    result = assess_compatibility(
        KUMO_NUMERIC,
        _input(schema, ("accel_rms_deviation_g",), units, ("accel",)),
        KumoDeviceCapabilities("imu", ("accel", "gyro")),
        dataset_has_independent_anomaly_labels=True,
        supported_feature_schemas=(IMU_FEATURE_SCHEMA_VERSION,),
        expected_units=("g",),
    )
    assert not result.input_configuration_compatible


def test_unqualified_device_does_not_pass_operational_gate() -> None:
    model = KumoModelCapabilities("candidate", 1, None, qualification_status="qualified")
    inp = _input(IMU_FEATURE_SCHEMA_VERSION, ("x",), ("g",), ("accel",))
    result = assess_compatibility(
        model,
        inp,
        KumoDeviceCapabilities("unvalidated", ("accel",)),
        dataset_has_independent_anomaly_labels=True,
        release_verified=True,
    )
    assert result.input_configuration_compatible
    assert not result.operationally_qualified


def test_imu_window_feature_schema_has_canonical_units_and_completed_timestamp() -> None:
    hz = 20.0
    ts = np.arange(40, dtype=np.int64) * 50
    samples = np.zeros((40, 6), dtype=np.float64)
    samples[:, 2] = 1.0
    result = extract_imu_feature_window(samples, ts, sampling_frequency_hz=hz)
    assert result.feature_names == IMU_FEATURE_NAMES
    assert result.available_at_ms == 1950
    assert result.values[0] == pytest.approx(1.0)
    assert result.values[3] == pytest.approx(0.0)
    assert result.values[6] == pytest.approx(0.0)


def test_imu_window_rejects_units_schema_rate_and_sensor_gaps() -> None:
    ts = np.arange(40, dtype=np.int64) * 50
    samples = np.zeros((40, 6), dtype=np.float64)
    samples[:, 2] = 1.0
    with pytest.raises(ValueError, match="sampling_frequency"):
        extract_imu_feature_window(samples, ts, sampling_frequency_hz=25)
    ts[20] += 200
    with pytest.raises(ValueError, match="gap"):
        extract_imu_feature_window(samples, ts, sampling_frequency_hz=20)


def test_causal_score_is_invariant_to_future_perturbation() -> None:
    values = np.arange(30, dtype=np.float64).reshape(15, 2)
    timestamps = np.arange(15, dtype=np.int64) * 2000

    def batch_score(x: np.ndarray) -> np.ndarray:
        # Deliberately whole-context normalized, as in retrospective SDK paths.
        centered = x[:, 0] - np.mean(x[:, 0])
        return np.array(np.abs(centered), dtype=np.float64, copy=True)

    first = score_causally(values, timestamps, batch_score, min_history=4, trailing_history=8)
    changed = values.copy()
    changed[10:] += 100_000
    second = score_causally(changed, timestamps, batch_score, min_history=4, trailing_history=8)
    assert [s.score for s in first[:10]] == [s.score for s in second[:10]]
    assert all(s.available_at_ms == s.timestamp_ms for s in first)
    assert first[0].score is None
    assert first[3].score is not None


def test_periodic_mode_emits_completed_window_scores_at_analysis_timestamps() -> None:
    values = np.arange(20, dtype=np.float64).reshape(10, 2)
    timestamps = np.arange(10, dtype=np.int64) * 2000
    scored = score_periodically(
        values,
        timestamps,
        lambda x: np.sum(x, axis=1),
        interval_rows=3,
        window_rows=5,
        min_history=3,
    )
    assert [item.timestamp_ms for item in scored] == [4000, 10000, 16000]
    assert [item.mode for item in scored] == ["periodic_completed_window"] * 3
    assert all(item.available_at_ms == item.timestamp_ms for item in scored)


def test_statistical_candidates_return_causal_scores_after_warmup() -> None:
    x = np.column_stack([np.sin(np.arange(100) / 5), np.cos(np.arange(100) / 7)])
    for result in (
        rolling_zscore(x, history=30, min_history=10),
        rolling_mad(x, history=30, min_history=10),
        ewma_residual(x, min_history=10),
        robust_multivariate_distance(x, history=30, min_history=10),
    ):
        assert not result.available[:10].any()
        assert result.available[10:].all()
        assert np.isfinite(result.scores[result.available]).all()


def test_motion_anomalies_and_sensor_faults_have_separate_masks() -> None:
    x = np.tile(np.array([[0.01, 0.02, 0.03, 0.04, 1.0]]), (80, 1))
    injected = inject_motion_anomaly(x, kind="abrupt_change", start_index=30, duration=10)
    assert injected.anomaly_mask.sum() == 10
    assert injected.provenance == "synthetic_engineering_only"
    fault = inject_sensor_fault(x, kind="disconnection", start_index=50, duration=5)
    assert fault.fault_mask.sum() == 5
    assert not fault.valid_mask[50:55].any()
    assert np.isnan(fault.values[50:55]).all()
    flatline = inject_sensor_fault(x, kind="flatline", start_index=20, duration=5)
    assert flatline.fault_mask[20:25].all()
    assert flatline.valid_mask[20:25].all()  # quality detector still needs qualification
    saturation = inject_sensor_fault(x, kind="saturation", start_index=20, duration=5)
    assert not saturation.valid_mask[20:25].any()
    assert np.isfinite(saturation.values[20:25]).all()
    missing = inject_sensor_fault(x, kind="missing_interval", start_index=10, duration=5)
    assert not missing.valid_mask[10:15].any()


def test_worker_prototype_is_disabled_gated_idempotent_and_backpressured() -> None:
    async def infer(observation: MotionFeatureObservation) -> float:
        return sum(observation.features)

    worker = MotionAnomalyWorkerPrototype(
        infer=infer,
        model_version="candidate-0.1.0",
        feature_schema_version=IMU_FEATURE_SCHEMA_VERSION,
        queue_capacity=1,
    )
    with pytest.raises(PermissionError):
        worker.enable()
    worker.capability_enabled = True
    worker.consent_gate_enabled = True
    worker.enable()
    first = MotionFeatureObservation(
        "obs-1", "device-1", IMU_FEATURE_SCHEMA_VERSION, (1.0, 2.0), 1000, True, True
    )
    second = MotionFeatureObservation(
        "obs-2", "device-1", IMU_FEATURE_SCHEMA_VERSION, (2.0, 3.0), 2000, True, True
    )
    assert worker.submit(first)
    assert not worker.submit(first)
    with pytest.raises(BackpressureError):
        worker.submit(second)
    result = asyncio.run(worker.process_one())
    assert result is not None and result.score == 3.0
    assert result.model_version == "candidate-0.1.0"
    assert not worker.submit(first)
    with pytest.raises(PermissionError):
        worker.rollback_model("rollback-0.0.1")
    worker.disable()
    worker.rollback_model("rollback-0.0.1")
    assert worker.model_version == "rollback-0.0.1"
    with pytest.raises(PermissionError):
        worker.submit(second)


def test_worker_prototype_retries_are_bounded() -> None:
    attempts = 0

    async def infer(_: MotionFeatureObservation) -> float:
        nonlocal attempts
        attempts += 1
        if attempts <= 2:
            raise RuntimeError("temporary failure")
        return 0.25

    worker = MotionAnomalyWorkerPrototype(
        infer=infer,
        model_version="candidate-0.1.0",
        feature_schema_version=IMU_FEATURE_SCHEMA_VERSION,
        max_retries=2,
        capability_enabled=True,
        consent_gate_enabled=True,
    )
    worker.enable()
    obs = MotionFeatureObservation(
        "retry-obs", "device-1", IMU_FEATURE_SCHEMA_VERSION, (1.0,), 1000, True, True
    )
    worker.submit(obs)
    result = asyncio.run(worker.process_one())
    assert result is not None and result.score == 0.25
    assert attempts == 3
