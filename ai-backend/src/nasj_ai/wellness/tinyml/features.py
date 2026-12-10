"""Deterministic NumPy-based motion feature extraction for TinyML and classical ML."""

from __future__ import annotations

import numpy as np

from nasj_ai.wellness.tinyml.data import CHANNEL_ORDER

FEATURE_SCHEMA_VERSION = "1.0.0"

_AXIS_STATS = ("mean", "std", "rms", "min", "max", "range", "median", "iqr", "mad")

_MAGNITUDE_FEATURES = (
    "accel_mag_mean",
    "accel_mag_std",
    "accel_mag_rms",
    "accel_mag_min",
    "accel_mag_max",
    "accel_dev_1g_mean",
    "accel_dev_1g_rms",
    "accel_dev_1g_max",
    "motion_energy",
    "gyro_mag_mean",
    "gyro_mag_std",
    "gyro_mag_rms",
    "gyro_mag_max",
    "gyro_mag_iqr",
)

_TEMPORAL_FEATURES = (
    "accel_mean_abs_diff",
    "gyro_mean_abs_diff",
    "accel_jerk_rms_gps",
    "gyro_jerk_rms_dpss",
    "accel_sma",
    "gyro_sma",
    "accel_zcr",
    "gyro_zcr",
    "accel_dev_active_fraction",
)

_FFT_FEATURES = (
    "accel_mag_dom_freq_hz",
    "accel_mag_spectral_energy",
    "accel_mag_spectral_entropy",
    "gyro_mag_dom_freq_hz",
    "gyro_mag_spectral_energy",
    "gyro_mag_spectral_entropy",
)


def feature_names(*, include_temporal: bool = True, include_fft: bool = False) -> list[str]:
    """Return the fixed deterministic feature ordering."""
    names: list[str] = []
    for ch in CHANNEL_ORDER:
        for stat in _AXIS_STATS:
            names.append(f"{ch}_{stat}")
    names.extend(_MAGNITUDE_FEATURES)
    if include_temporal:
        names.extend(_TEMPORAL_FEATURES)
    if include_fft:
        names.extend(_FFT_FEATURES)
    return names


def extract_batch_features(
    windows: np.ndarray,
    *,
    sampling_frequency_hz: float = 20.0,
    include_temporal: bool = True,
    include_fft: bool = False,
    motion_deviation_g: float = 0.1,
) -> np.ndarray:
    """Extract deterministic per-window features for a batch of shape (N, T, 6)."""
    if windows.ndim != 3 or windows.shape[2] != 6 or windows.shape[1] < 2:
        raise ValueError(f"Expected shape (N, T>=2, 6), got {windows.shape}")
    if sampling_frequency_hz <= 0.0 or not np.isfinite(sampling_frequency_hz):
        raise ValueError("sampling_frequency_hz must be finite and > 0")
    if not np.all(np.isfinite(windows)):
        raise ValueError("Input windows contain nonfinite values")

    n_win, n_t, _ = windows.shape
    dt_s = 1.0 / sampling_frequency_hz
    cols: list[np.ndarray] = []

    # 1. Per-axis statistical features (6 * 9 = 54)
    means = np.mean(windows, axis=1)
    stds = np.std(windows, axis=1)
    rms = np.sqrt(np.mean(windows**2, axis=1))
    mins = np.min(windows, axis=1)
    maxs = np.max(windows, axis=1)
    ranges = maxs - mins
    medians = np.median(windows, axis=1)
    q75, q25 = np.percentile(windows, [75, 25], axis=1)
    iqrs = q75 - q25
    mads = np.mean(np.abs(windows - means[:, None, :]), axis=1)

    for c_idx in range(6):
        cols.extend(
            [
                means[:, c_idx],
                stds[:, c_idx],
                rms[:, c_idx],
                mins[:, c_idx],
                maxs[:, c_idx],
                ranges[:, c_idx],
                medians[:, c_idx],
                iqrs[:, c_idx],
                mads[:, c_idx],
            ]
        )

    # 2. Motion magnitude features (14)
    accel = windows[:, :, :3]
    gyro = windows[:, :, 3:]
    accel_mag = np.linalg.norm(accel, axis=2)
    gyro_mag = np.linalg.norm(gyro, axis=2)
    accel_dev = np.abs(accel_mag - 1.0)
    accel_dev_sq = (accel_mag - 1.0) ** 2

    gq75, gq25 = np.percentile(gyro_mag, [75, 25], axis=1)
    cols.extend(
        [
            np.mean(accel_mag, axis=1),
            np.std(accel_mag, axis=1),
            np.sqrt(np.mean(accel_mag**2, axis=1)),
            np.min(accel_mag, axis=1),
            np.max(accel_mag, axis=1),
            np.mean(accel_dev, axis=1),
            np.sqrt(np.mean(accel_dev_sq, axis=1)),
            np.max(accel_dev, axis=1),
            np.mean(accel_dev_sq, axis=1),
            np.mean(gyro_mag, axis=1),
            np.std(gyro_mag, axis=1),
            np.sqrt(np.mean(gyro_mag**2, axis=1)),
            np.max(gyro_mag, axis=1),
            gq75 - gq25,
        ]
    )

    # 3. Temporal features (9)
    if include_temporal:
        a_diff = np.diff(accel, axis=1)
        g_diff = np.diff(gyro, axis=1)
        a_centered = accel - means[:, None, :3]
        g_centered = gyro - means[:, None, 3:]
        a_zcr = np.mean(
            np.mean((a_centered[:, :-1, :] * a_centered[:, 1:, :]) < 0.0, axis=1),
            axis=1,
        )
        g_zcr = np.mean(
            np.mean((g_centered[:, :-1, :] * g_centered[:, 1:, :]) < 0.0, axis=1),
            axis=1,
        )
        cols.extend(
            [
                np.mean(np.abs(a_diff), axis=(1, 2)),
                np.mean(np.abs(g_diff), axis=(1, 2)),
                np.sqrt(np.mean((a_diff / dt_s) ** 2, axis=(1, 2))),
                np.sqrt(np.mean((g_diff / dt_s) ** 2, axis=(1, 2))),
                np.mean(np.sum(np.abs(accel), axis=2), axis=1),
                np.mean(np.sum(np.abs(gyro), axis=2), axis=1),
                a_zcr,
                g_zcr,
                np.mean(accel_dev >= motion_deviation_g, axis=1),
            ]
        )

    # 4. Optional lightweight FFT features (6)
    if include_fft:
        freqs = np.fft.rfftfreq(n_t, d=dt_s)
        for sig_mag in (accel_mag, gyro_mag):
            centered = sig_mag - np.mean(sig_mag, axis=1, keepdims=True)
            power = np.abs(np.fft.rfft(centered, axis=1)) ** 2
            # Exclude DC bin (index 0) for dominant frequency
            if power.shape[1] > 1:
                dom_idx = np.argmax(power[:, 1:], axis=1) + 1
                dom_freq = freqs[dom_idx]
                ac_power = power[:, 1:]
            else:
                dom_freq = np.zeros(n_win, dtype=np.float64)
                ac_power = power
            total_energy = np.sum(ac_power, axis=1)
            safe_energy = np.where(total_energy > 1e-12, total_energy, 1.0)
            probs = ac_power / safe_energy[:, None]
            probs_safe = np.where(probs > 1e-12, probs, 1.0)
            entropy = -np.sum(np.where(probs > 1e-12, probs * np.log2(probs_safe), 0.0), axis=1)
            cols.extend([dom_freq, total_energy, entropy])

    return np.column_stack(cols).astype(np.float64, copy=False)


def extract_window_features(
    window: np.ndarray,
    *,
    sampling_frequency_hz: float = 20.0,
    include_temporal: bool = True,
    include_fft: bool = False,
    motion_deviation_g: float = 0.1,
) -> np.ndarray:
    """Extract deterministic 1D feature vector for a single (T, 6) window."""
    if window.ndim != 2 or window.shape[1] != 6:
        raise ValueError(f"Expected 2D window (T, 6), got {window.shape}")
    batch = extract_batch_features(
        window[None, :, :],
        sampling_frequency_hz=sampling_frequency_hz,
        include_temporal=include_temporal,
        include_fft=include_fft,
        motion_deviation_g=motion_deviation_g,
    )
    return np.asarray(batch[0], dtype=np.float64)
