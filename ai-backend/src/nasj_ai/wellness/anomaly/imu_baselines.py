"""Small causal baselines for IMU feature-series comparisons."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class BaselineScores:
    scores: np.ndarray
    available: np.ndarray
    name: str
    parameters: dict[str, float | int]


def _validate(values: np.ndarray) -> np.ndarray:
    x = np.asarray(values, dtype=np.float64)
    if x.ndim != 2 or len(x) == 0:
        raise ValueError("values must be a nonempty (T,C) matrix")
    return x


def rolling_zscore(
    values: np.ndarray, *, history: int = 60, min_history: int = 20
) -> BaselineScores:
    x = _validate(values)
    if history < min_history or min_history < 2:
        raise ValueError("history must be >= min_history >= 2")
    out = np.full(len(x), np.nan)
    buf: deque[np.ndarray] = deque(maxlen=history)
    for i, row in enumerate(x):
        if not np.all(np.isfinite(row)):
            buf.clear()
            continue
        if len(buf) >= min_history:
            h = np.stack(buf)
            scale = np.maximum(np.std(h, axis=0), 1e-6)
            out[i] = np.max(np.abs((row - np.mean(h, axis=0)) / scale))
        buf.append(row.copy())
    return BaselineScores(
        out, np.isfinite(out), "rolling_zscore", {"history": history, "min_history": min_history}
    )


def rolling_mad(values: np.ndarray, *, history: int = 60, min_history: int = 20) -> BaselineScores:
    x = _validate(values)
    if history < min_history or min_history < 2:
        raise ValueError("history must be >= min_history >= 2")
    out = np.full(len(x), np.nan)
    buf: deque[np.ndarray] = deque(maxlen=history)
    for i, row in enumerate(x):
        if not np.all(np.isfinite(row)):
            buf.clear()
            continue
        if len(buf) >= min_history:
            h = np.stack(buf)
            med = np.median(h, axis=0)
            scale = np.maximum(1.4826 * np.median(np.abs(h - med), axis=0), 1e-6)
            out[i] = np.max(np.abs(row - med) / scale)
        buf.append(row.copy())
    return BaselineScores(
        out, np.isfinite(out), "rolling_mad", {"history": history, "min_history": min_history}
    )


def ewma_residual(
    values: np.ndarray, *, alpha: float = 0.15, min_history: int = 20
) -> BaselineScores:
    x = _validate(values)
    if not 0.0 < alpha <= 1.0 or min_history < 2:
        raise ValueError("require 0 < alpha <= 1 and min_history >= 2")
    out = np.full(len(x), np.nan)
    mean = np.zeros(x.shape[1], dtype=np.float64)
    var = np.zeros(x.shape[1], dtype=np.float64)
    count = 0
    for i, row in enumerate(x):
        if not np.all(np.isfinite(row)):
            count = 0
            mean.fill(0)
            var.fill(0)
            continue
        if count >= min_history:
            out[i] = np.max(np.abs(row - mean) / np.maximum(np.sqrt(var), 1e-6))
        if count == 0:
            mean[:] = row
        else:
            delta = row - mean
            mean += alpha * delta
            var = (1.0 - alpha) * (var + alpha * delta**2)
        count += 1
    return BaselineScores(
        out, np.isfinite(out), "ewma", {"alpha": alpha, "min_history": min_history}
    )


def robust_multivariate_distance(
    values: np.ndarray, *, history: int = 60, min_history: int = 30, ridge: float = 1e-3
) -> BaselineScores:
    """Causal robust-center/shrunk-covariance Mahalanobis distance."""
    x = _validate(values)
    if history < min_history or min_history < 3 or ridge <= 0:
        raise ValueError("require history >= min_history >= 3 and ridge > 0")
    out = np.full(len(x), np.nan)
    buf: deque[np.ndarray] = deque(maxlen=history)
    for i, row in enumerate(x):
        if not np.all(np.isfinite(row)):
            buf.clear()
            continue
        if len(buf) >= min_history:
            h = np.stack(buf)
            center = np.median(h, axis=0)
            residual = h - center
            cov = np.atleast_2d(np.cov(residual, rowvar=False, ddof=1))
            cov += ridge * np.eye(x.shape[1])
            delta = row - center
            out[i] = float(np.sqrt(max(0.0, delta @ np.linalg.pinv(cov) @ delta)))
        buf.append(row.copy())
    return BaselineScores(
        out,
        np.isfinite(out),
        "robust_multivariate_distance",
        {"history": history, "min_history": min_history, "ridge": ridge},
    )
