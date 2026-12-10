"""IMU-only anomaly feature schema and causal window construction."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

IMU_FEATURE_SCHEMA_VERSION = "imu-motion-anomaly/1.0.0"
IMU_FEATURE_NAMES = (
    "accel_magnitude_mean_g",
    "accel_magnitude_std_g",
    "accel_magnitude_rms_g",
    "accel_rms_deviation_g",
    "gyro_magnitude_mean_dps",
    "gyro_magnitude_std_dps",
    "gyro_magnitude_rms_dps",
    "accel_jerk_rms_g_per_s",
    "gyro_jerk_rms_dps_per_s",
    "signal_magnitude_area_g",
    "active_sample_fraction",
    "motion_energy_g2",
)
IMU_FEATURE_UNITS = (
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
)


@dataclass(frozen=True)
class IMUFeatureWindow:
    values: np.ndarray
    feature_names: tuple[str, ...]
    units: tuple[str, ...]
    start_timestamp_ms: int
    end_timestamp_ms: int
    available_at_ms: int
    sampling_frequency_hz: float
    schema_version: str = IMU_FEATURE_SCHEMA_VERSION


def extract_imu_feature_window(
    samples: np.ndarray,
    timestamps_ms: np.ndarray,
    *,
    sampling_frequency_hz: float,
    expected_frequency_hz: float = 20.0,
    window_samples: int = 40,
    max_gap_factor: float = 1.5,
    accel_limit_g: float = 16.0,
    gyro_limit_dps: float = 2000.0,
) -> IMUFeatureWindow:
    """Extract one completed 2 s (40 x 6 at 20 Hz) feature window.

    Channel order is [ax, ay, az, gx, gy, gz], matching the embedded motion API.
    Missing, nonfinite, saturated, or gapped windows are rejected, never imputed.
    """
    x = np.asarray(samples, dtype=np.float64)
    ts = np.asarray(timestamps_ms, dtype=np.int64)
    if not np.isfinite(sampling_frequency_hz) or sampling_frequency_hz != expected_frequency_hz:
        raise ValueError(f"sampling_frequency_hz must equal {expected_frequency_hz:g} Hz")
    if x.shape != (window_samples, 6) or ts.shape != (window_samples,):
        raise ValueError(
            f"expected samples ({window_samples}, 6) and timestamps ({window_samples},)"
        )
    if not np.all(np.isfinite(x)):
        raise ValueError("missing or nonfinite samples make the feature window unavailable")
    if np.any(np.abs(x[:, :3]) > accel_limit_g) or np.any(np.abs(x[:, 3:]) > gyro_limit_dps):
        raise ValueError("saturated or out-of-range sensor values make the window unavailable")
    dt_ms = 1000.0 / sampling_frequency_hz
    if np.any(np.diff(ts) <= 0) or np.any(np.diff(ts) > max_gap_factor * dt_ms):
        raise ValueError("timestamps must be increasing without a material sample gap")
    accel = x[:, :3]
    gyro = x[:, 3:]
    accel_mag = np.linalg.norm(accel, axis=1)
    accel_mag_deviation = np.linalg.norm(accel, axis=1) - 1.0
    gyro_mag = np.linalg.norm(gyro, axis=1)
    accel_jerk = np.diff(accel, axis=0) * sampling_frequency_hz
    gyro_jerk = np.diff(gyro, axis=0) * sampling_frequency_hz
    values = np.asarray(
        [
            np.mean(accel_mag),
            np.std(accel_mag),
            np.sqrt(np.mean(accel_mag**2)),
            np.sqrt(np.mean(accel_mag_deviation**2)),
            np.mean(gyro_mag),
            np.std(gyro_mag),
            np.sqrt(np.mean(gyro_mag**2)),
            np.sqrt(np.mean(np.sum(accel_jerk**2, axis=1))),
            np.sqrt(np.mean(np.sum(gyro_jerk**2, axis=1))),
            np.mean(np.sum(np.abs(accel), axis=1)),
            np.mean(np.abs(accel_mag_deviation) >= 0.1),
            np.mean(accel_mag_deviation**2),
        ],
        dtype=np.float64,
    )
    return IMUFeatureWindow(
        values=values,
        feature_names=IMU_FEATURE_NAMES,
        units=IMU_FEATURE_UNITS,
        start_timestamp_ms=int(ts[0]),
        end_timestamp_ms=int(ts[-1]),
        available_at_ms=int(ts[-1]),
        sampling_frequency_hz=float(sampling_frequency_hz),
    )
