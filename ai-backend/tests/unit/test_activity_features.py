import math

import numpy as np
import pytest

from nasj_ai.wellness.tinyml.features import (
    FEATURE_SCHEMA_VERSION,
    extract_batch_features,
    extract_window_features,
    feature_names,
)


def test_golden_constant_gravity_and_zero_gyro() -> None:
    window = np.zeros((40, 6), dtype=np.float64)
    window[:, 2] = 1.0  # Constant [0, 0, 1] g, zero gyro
    names = feature_names(include_temporal=True, include_fft=False)
    vec = extract_window_features(window, sampling_frequency_hz=20.0)
    assert len(vec) == len(names) == 77
    feat = dict(zip(names, vec, strict=True))

    assert feat["accel_z_g_mean"] == pytest.approx(1.0)
    assert feat["accel_z_g_std"] == pytest.approx(0.0)
    assert feat["accel_mag_mean"] == pytest.approx(1.0)
    assert feat["accel_dev_1g_mean"] == pytest.approx(0.0)
    assert feat["motion_energy"] == pytest.approx(0.0)
    assert feat["gyro_mag_mean"] == pytest.approx(0.0)
    assert feat["accel_jerk_rms_gps"] == pytest.approx(0.0)
    assert feat["accel_dev_active_fraction"] == pytest.approx(0.0)


def test_golden_periodic_motion_and_sampling_rate_jerk() -> None:
    t = np.arange(40, dtype=np.float64) / 20.0
    window = np.zeros((40, 6), dtype=np.float64)
    window[:, 0] = 0.3 * np.sin(2.0 * math.pi * 2.0 * t)
    window[:, 2] = 1.0
    window[:, 3] = 40.0 * np.cos(2.0 * math.pi * 2.0 * t)

    names = feature_names(include_temporal=True, include_fft=True)
    assert len(names) == 83
    v20 = extract_window_features(window, sampling_frequency_hz=20.0, include_fft=True)
    v40 = extract_window_features(window, sampling_frequency_hz=40.0, include_fft=True)
    f20 = dict(zip(names, v20, strict=True))
    f40 = dict(zip(names, v40, strict=True))

    assert f20["accel_mag_dom_freq_hz"] > 0.0
    assert f40["accel_jerk_rms_gps"] == pytest.approx(2.0 * f20["accel_jerk_rms_gps"])
    assert f20["gyro_mag_mean"] > 10.0


def test_golden_changing_orientation_preserves_1g_magnitude() -> None:
    window = np.zeros((40, 6), dtype=np.float64)
    theta = np.linspace(0.0, math.pi / 2.0, 40)
    window[:, 0] = np.sin(theta)
    window[:, 2] = np.cos(theta)
    names = feature_names(include_temporal=True, include_fft=False)
    feat = dict(zip(names, extract_window_features(window), strict=True))
    assert feat["accel_mag_mean"] == pytest.approx(1.0)
    assert feat["accel_dev_1g_mean"] == pytest.approx(0.0, abs=1e-12)


def test_batch_matches_single_and_rejects_invalid_inputs() -> None:
    rng = np.random.default_rng(42)
    batch = rng.normal(0.0, 0.2, size=(5, 40, 6))
    batch[:, :, 2] += 1.0

    b_feats = extract_batch_features(batch, include_temporal=True, include_fft=True)
    for i in range(5):
        s_feat = extract_window_features(batch[i], include_temporal=True, include_fft=True)
        assert np.allclose(b_feats[i], s_feat)

    assert FEATURE_SCHEMA_VERSION == "1.0.0"

    bad = batch.copy()
    bad[2, 5, 0] = np.nan
    with pytest.raises(ValueError, match="nonfinite"):
        extract_batch_features(bad)

    with pytest.raises(ValueError, match="Expected shape"):
        extract_batch_features(np.zeros((2, 1, 6)))
