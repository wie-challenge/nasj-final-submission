"""Deterministic reference baselines for WISDM activity and motion benchmarking."""

from __future__ import annotations

from collections import Counter

import numpy as np

from nasj_ai.wellness.tinyml.config import CandidateMotionThreshold

MOTION_LABELS = ("active_motion", "low_motion", "unknown")


class MajorityClassBaseline:
    """Baseline A: predicts the most frequent class observed in the training split."""

    def __init__(self) -> None:
        self.majority_class: str | None = None

    def fit(self, train_labels: list[str]) -> str:
        if not train_labels:
            raise ValueError("train_labels cannot be empty")
        counts = Counter(train_labels)
        self.majority_class = counts.most_common(1)[0][0]
        return self.majority_class

    def predict(self, n_samples: int) -> list[str]:
        if self.majority_class is None:
            raise RuntimeError("MajorityClassBaseline must be fitted before predict")
        return [self.majority_class] * n_samples


class SimulatorMotionRuleBaseline:
    """Baseline B: reproduces iot/simulator's `abs(||a|| - 1.0) >= 0.1 g` motion rule."""

    def __init__(
        self,
        *,
        motion_deviation_g: float = 0.1,
        active_fraction_threshold: float = 0.2,
    ) -> None:
        self.motion_deviation_g = motion_deviation_g
        self.active_fraction_threshold = active_fraction_threshold

    def predict(
        self,
        windows: np.ndarray,
        valid_mask: np.ndarray | None = None,
    ) -> list[str]:
        if windows.ndim != 3 or windows.shape[2] < 3:
            raise ValueError(f"Expected (N, T, >=3), got {windows.shape}")
        accel = windows[:, :, :3]
        mag = np.linalg.norm(accel, axis=2)
        sample_active = np.abs(mag - 1.0) >= self.motion_deviation_g
        active_frac = np.mean(sample_active, axis=1)
        finite_ok = np.all(np.isfinite(accel), axis=(1, 2))
        if valid_mask is not None:
            finite_ok = finite_ok & valid_mask

        preds: list[str] = []
        for idx in range(len(windows)):
            if not finite_ok[idx]:
                preds.append("unknown")
            elif active_frac[idx] >= self.active_fraction_threshold:
                preds.append("active_motion")
            else:
                preds.append("low_motion")
        return preds


class ImprovedMotionDetectorBaseline:
    """Baseline C: combined accelerometer + gyroscope deterministic motion detector."""

    def __init__(self, threshold: CandidateMotionThreshold) -> None:
        self.threshold = threshold

    def predict(
        self,
        windows: np.ndarray,
        valid_mask: np.ndarray | None = None,
    ) -> list[str]:
        if windows.ndim != 3 or windows.shape[2] != 6:
            raise ValueError(f"Expected (N, T, 6), got {windows.shape}")
        accel = windows[:, :, :3]
        gyro = windows[:, :, 3:]
        accel_mag = np.linalg.norm(accel, axis=2)
        gyro_mag = np.linalg.norm(gyro, axis=2)

        active_frac = np.mean(np.abs(accel_mag - 1.0) >= self.threshold.accel_dev_g, axis=1)
        accel_std = np.std(accel_mag, axis=1)
        gyro_mean = np.mean(gyro_mag, axis=1)
        finite_ok = np.all(np.isfinite(windows), axis=(1, 2))
        if valid_mask is not None:
            finite_ok = finite_ok & valid_mask

        preds: list[str] = []
        for idx in range(len(windows)):
            if not finite_ok[idx]:
                preds.append("unknown")
            elif active_frac[idx] >= self.threshold.min_active_fraction or (
                gyro_mean[idx] >= self.threshold.min_gyro_mag_dps
                and accel_std[idx] >= self.threshold.min_accel_std_g
            ):
                preds.append("active_motion")
            else:
                preds.append("low_motion")
        return preds
