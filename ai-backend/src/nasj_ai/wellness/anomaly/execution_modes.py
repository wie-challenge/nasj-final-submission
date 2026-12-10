"""Explicit Kumo research execution wrappers for retrospective, causal, periodic use."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class PointScore:
    timestamp_ms: int
    score: float | None
    available_at_ms: int
    mode: str
    context_start_ms: int | None
    context_end_ms: int | None


def score_causally(
    values: np.ndarray,
    timestamps_ms: np.ndarray,
    score_batch: Callable[[np.ndarray], np.ndarray],
    *,
    min_history: int,
    trailing_history: int,
) -> list[PointScore]:
    """Score only the latest point of a prefix ending at each timestamp.

    The SDK can normalize using the complete supplied batch, so historical output
    is discarded and each emitted point is rescored on a context containing no
    observations later than that point.
    """
    x = np.asarray(values, dtype=np.float64)
    ts = np.asarray(timestamps_ms, dtype=np.int64)
    if x.ndim != 2 or ts.ndim != 1 or len(x) != len(ts):
        raise ValueError("values must be (T,C) and timestamps must be (T,)")
    if np.any(np.diff(ts) <= 0):
        raise ValueError("timestamps must be strictly increasing")
    if min_history < 1 or trailing_history < min_history:
        raise ValueError("trailing_history must be >= min_history >= 1")
    result: list[PointScore] = []
    for i, timestamp in enumerate(ts):
        start = max(0, i - trailing_history + 1)
        context = x[start : i + 1]
        value: float | None = None
        context_start: int | None = None
        context_end: int | None = None
        if len(context) >= min_history:
            scores = np.asarray(score_batch(context), dtype=np.float64)
            if scores.shape != (len(context),):
                raise ValueError("score_batch must return one score per input row")
            if np.isfinite(scores[-1]):
                value = float(scores[-1])
                context_start = int(ts[start])
                context_end = int(timestamp)
        result.append(
            PointScore(
                timestamp_ms=int(timestamp),
                score=value,
                available_at_ms=int(timestamp),
                mode="causal_trailing_window",
                context_start_ms=context_start,
                context_end_ms=context_end,
            )
        )
    return result


def score_periodically(
    values: np.ndarray,
    timestamps_ms: np.ndarray,
    score_batch: Callable[[np.ndarray], np.ndarray],
    *,
    interval_rows: int,
    window_rows: int,
    min_history: int,
) -> list[PointScore]:
    """Score completed historical windows on a schedule; emit only interval end."""
    x = np.asarray(values, dtype=np.float64)
    ts = np.asarray(timestamps_ms, dtype=np.int64)
    if interval_rows < 1 or window_rows < min_history or min_history < 1:
        raise ValueError("require interval_rows >= 1 and window_rows >= min_history >= 1")
    if x.ndim != 2 or ts.shape != (len(x),):
        raise ValueError("values must be (T,C) and timestamps must be (T,)")
    out: list[PointScore] = []
    for end in range(interval_rows - 1, len(x), interval_rows):
        start = max(0, end - window_rows + 1)
        context = x[start : end + 1]
        score: float | None = None
        if len(context) >= min_history:
            scores = np.asarray(score_batch(context), dtype=np.float64)
            if scores.shape != (len(context),):
                raise ValueError("score_batch must return one score per input row")
            if np.isfinite(scores[-1]):
                score = float(scores[-1])
        out.append(
            PointScore(
                timestamp_ms=int(ts[end]),
                score=score,
                available_at_ms=int(ts[end]),
                mode="periodic_completed_window",
                context_start_ms=int(ts[start]),
                context_end_ms=int(ts[end]),
            )
        )
    return out
