"""Reproducible synthetic 6-axis IMU activity generator for CI tests and baselines."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from nasj_ai.wellness.contracts.common import ActivityLabel, SensorQualityStatus


def generate_synthetic_imu_session(
    *,
    participant_id: str,
    session_id: str,
    device_id: str = "sim_wrist_01",
    activity_label: ActivityLabel,
    duration_s: float = 10.0,
    sampling_frequency_hz: float = 20.0,
    seed: int = 42,
    sensor_quality: SensorQualityStatus = "valid",
    scenario_id: str = "synthetic_fixture",
    generator_version: str = "0.1.0",
) -> list[dict[str, Any]]:
    """Generate deterministic synthetic 6-axis IMU samples conforming to IMUSample."""
    rng = np.random.default_rng(seed)
    n_samples = max(1, int(round(duration_s * sampling_frequency_hz)))
    t = np.arange(n_samples, dtype=np.float64) / sampling_frequency_hz
    ts_ms = np.round(t * 1000.0).astype(np.int64)

    # Random slight wrist orientation offset
    tilt_x = float(rng.uniform(-0.15, 0.15))
    tilt_y = float(rng.uniform(-0.15, 0.15))
    gravity_z = math.sqrt(max(0.0, 1.0 - tilt_x**2 - tilt_y**2))

    accel = np.column_stack(
        [
            np.full(n_samples, tilt_x),
            np.full(n_samples, tilt_y),
            np.full(n_samples, gravity_z),
        ]
    )
    gyro = np.zeros((n_samples, 3), dtype=np.float64)

    if activity_label == "resting":
        accel += rng.normal(0.0, 0.012, size=(n_samples, 3))
        gyro += rng.normal(0.0, 0.8, size=(n_samples, 3))
    elif activity_label == "working":
        freq_hz = float(rng.uniform(0.8, 2.2))
        amp_g = float(rng.uniform(0.15, 0.45))
        # Illustrative craft-like repetitive motion with brief pauses
        envelope = 0.5 + 0.5 * np.sign(np.sin(2.0 * math.pi * 0.15 * t + rng.uniform(0, math.pi)))
        envelope = np.where(envelope > 0, 1.0, 0.15)
        accel[:, 0] += envelope * amp_g * np.sin(2.0 * math.pi * freq_hz * t)
        accel[:, 1] += envelope * (0.6 * amp_g) * np.cos(2.0 * math.pi * freq_hz * t)
        accel[:, 2] += envelope * (0.3 * amp_g) * np.sin(4.0 * math.pi * freq_hz * t)
        gyro[:, 0] += envelope * 45.0 * np.cos(2.0 * math.pi * freq_hz * t)
        gyro[:, 1] += envelope * 30.0 * np.sin(2.0 * math.pi * freq_hz * t)
        accel += rng.normal(0.0, 0.02, size=(n_samples, 3))
        gyro += rng.normal(0.0, 2.0, size=(n_samples, 3))
    elif activity_label == "walking":
        step_hz = float(rng.uniform(1.6, 2.1))
        accel[:, 0] += 0.35 * np.sin(2.0 * math.pi * step_hz * t)
        accel[:, 2] += 0.55 * np.sin(4.0 * math.pi * step_hz * t)
        gyro[:, 1] += 70.0 * np.sin(2.0 * math.pi * step_hz * t)
        accel += rng.normal(0.0, 0.03, size=(n_samples, 3))
        gyro += rng.normal(0.0, 3.0, size=(n_samples, 3))
    elif activity_label == "unknown":
        accel[:, 0] += 0.25 * np.sin(2.0 * math.pi * 0.7 * t) + 0.15 * np.cos(
            2.0 * math.pi * 3.1 * t
        )
        gyro[:, 2] += 25.0 * np.sin(2.0 * math.pi * 0.5 * t)
        accel += rng.normal(0.0, 0.04, size=(n_samples, 3))
        gyro += rng.normal(0.0, 4.0, size=(n_samples, 3))

    rows: list[dict[str, Any]] = []
    is_unavailable = sensor_quality in ("missing", "disconnected")
    for idx in range(n_samples):
        rows.append(
            {
                "schema_version": "1.0.0",
                "participant_id": participant_id,
                "session_id": session_id,
                "device_id": device_id,
                "sample_index": idx,
                "timestamp_ms": int(ts_ms[idx]),
                "accel_x_g": None if is_unavailable else float(accel[idx, 0]),
                "accel_y_g": None if is_unavailable else float(accel[idx, 1]),
                "accel_z_g": None if is_unavailable else float(accel[idx, 2]),
                "gyro_x_dps": None if is_unavailable else float(gyro[idx, 0]),
                "gyro_y_dps": None if is_unavailable else float(gyro[idx, 1]),
                "gyro_z_dps": None if is_unavailable else float(gyro[idx, 2]),
                "sampling_frequency_hz": float(sampling_frequency_hz),
                "activity_label": activity_label,
                "label_source": "synthetic_ground_truth",
                "sensor_quality": sensor_quality,
                "data_provenance": "synthetic",
                "scenario_id": scenario_id,
                "generator_version": generator_version,
            }
        )
    return rows
