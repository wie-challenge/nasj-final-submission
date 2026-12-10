import numpy as np

from nasj_ai.wellness.contracts import IMUSample, PhysiologicalSample
from nasj_ai.wellness.datasets.generators.anomalies import (
    INJECTION_TYPES,
    inject_controlled_anomaly,
)
from nasj_ai.wellness.datasets.generators.imu import generate_synthetic_imu_session
from nasj_ai.wellness.datasets.generators.physiological import (
    generate_synthetic_physiological_session,
)


def test_synthetic_imu_generator_determinism_and_contracts() -> None:
    s1 = generate_synthetic_imu_session(
        participant_id="synth_p001",
        session_id="sess_01",
        activity_label="working",
        duration_s=5.0,
        sampling_frequency_hz=20.0,
        seed=42,
    )
    s2 = generate_synthetic_imu_session(
        participant_id="synth_p001",
        session_id="sess_01",
        activity_label="working",
        duration_s=5.0,
        sampling_frequency_hz=20.0,
        seed=42,
    )
    s3 = generate_synthetic_imu_session(
        participant_id="synth_p001",
        session_id="sess_01",
        activity_label="working",
        duration_s=5.0,
        sampling_frequency_hz=20.0,
        seed=99,
    )
    assert s1 == s2
    assert s1 != s3
    assert len(s1) == 100
    for row in s1:
        IMUSample(**row)


def test_synthetic_imu_missing_data_uses_none_not_zero() -> None:
    rows = generate_synthetic_imu_session(
        participant_id="synth_p001",
        session_id="sess_missing",
        activity_label="unknown",
        duration_s=2.0,
        sampling_frequency_hz=20.0,
        seed=7,
        sensor_quality="disconnected",
    )
    assert all(r["accel_x_g"] is None for r in rows)
    for row in rows:
        IMUSample(**row)


def test_synthetic_physiological_and_all_anomaly_injections() -> None:
    normal = generate_synthetic_physiological_session(
        participant_id="synth_p001",
        session_id="phys_norm",
        duration_s=30.0,
        seed=42,
        include_gsr=True,
    )
    assert len(normal) == 30
    for row in normal:
        sample = PhysiologicalSample(**row)
        assert sample.is_anomaly is False

    for inj_type in INJECTION_TYPES:
        rows = generate_synthetic_physiological_session(
            participant_id="synth_p001",
            session_id=f"phys_{inj_type}",
            duration_s=40.0,
            seed=42,
            include_gsr=True,
            anomaly_type=inj_type,
            scenario_id=f"scenario_{inj_type}",
        )
        assert any(r["anomaly_label"] == inj_type for r in rows)
        for row in rows:
            PhysiologicalSample(**row)


def test_controlled_anomaly_injector_determinism() -> None:
    hr = np.full(60, 72.0)
    mot = np.full(60, 0.05)
    eda = np.full(60, 1.2)
    r1 = inject_controlled_anomaly(
        source_sequence_id="seq_1",
        heart_rate_bpm=hr,
        motion_energy=mot,
        eda_or_gsr=eda,
        injection_type="gradual_drift",
        seed=123,
    )
    r2 = inject_controlled_anomaly(
        source_sequence_id="seq_1",
        heart_rate_bpm=hr,
        motion_energy=mot,
        eda_or_gsr=eda,
        injection_type="gradual_drift",
        seed=123,
    )
    assert np.allclose(r1.heart_rate_bpm, r2.heart_rate_bpm)
    assert r1.metadata["is_synthetic_modification"] is True
