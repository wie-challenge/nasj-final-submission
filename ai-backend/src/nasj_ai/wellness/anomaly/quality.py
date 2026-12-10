"""Deterministic sensor-quality state assessment for physiological time series."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Literal

import numpy as np

from nasj_ai.wellness.anomaly.data import PhysiologicalSequence

QualityState = Literal[
    "valid",
    "missing_data",
    "nonfinite",
    "invalid_timestamp",
    "sensor_disconnection",
    "flatline",
    "unsupported_channel_combination",
    "insufficient_history",
]


@dataclass(frozen=True)
class SequenceQualityReport:
    """Per-timestep deterministic quality assessment for one sequence."""

    channel_valid: np.ndarray  # bool, shape (T, C)
    row_valid: np.ndarray  # bool, shape (T,)
    quality_states: list[QualityState]  # length T
    reset_mask: np.ndarray  # bool, shape (T,) - True where timestamp gap/order requires state reset
    state_counts: dict[str, int]
    valid_coverage: float


def assess_sequence_quality(
    seq: PhysiologicalSequence,
    *,
    expected_dt_ms: int = 1000,
    flatline_window_s: int = 15,
    flatline_eps: float = 1e-6,
) -> SequenceQualityReport:
    """Classify each timestep into explicit quality states without using annotations."""
    n_t, n_c = seq.features.shape
    ch_valid = np.ones((n_t, n_c), dtype=bool)
    reset_mask = np.zeros(n_t, dtype=bool)
    reset_mask[0] = True

    states: list[QualityState] = []
    for t in range(n_t):
        if t > 0:
            dt = int(seq.timestamps_ms[t] - seq.timestamps_ms[t - 1])
            if dt <= 0:
                ch_valid[t, :] = False
                reset_mask[t] = True
                states.append("invalid_timestamp")
                continue
            if dt != expected_dt_ms:
                reset_mask[t] = True

        # Check signal_quality column for explicit disconnection
        if seq.signal_quality[t] == "disconnected":
            ch_valid[t, :] = False
            states.append("sensor_disconnection")
            continue

        row_missing = False
        row_nonfinite = False
        for c in range(n_c):
            avail = bool(seq.channel_available[t, c])
            val = seq.features[t, c]
            if not avail:
                ch_valid[t, c] = False
                row_missing = True
            elif not np.isfinite(val):
                ch_valid[t, c] = False
                row_nonfinite = True

        if not np.any(ch_valid[t, :]):
            if row_nonfinite:
                states.append("nonfinite")
            elif row_missing:
                states.append("missing_data")
            else:
                states.append("unsupported_channel_combination")
            continue

        # Causal flatline detection: all available channels flat over trailing flatline_window_s
        if t + 1 >= flatline_window_s and not np.any(reset_mask[t - flatline_window_s + 1 : t + 1]):
            all_flat = True
            for c in range(n_c):
                if not ch_valid[t, c]:
                    continue
                win = seq.features[t - flatline_window_s + 1 : t + 1, c]
                if not np.all(np.isfinite(win)) or float(np.max(win) - np.min(win)) > flatline_eps:
                    all_flat = False
                    break
            if all_flat:
                ch_valid[t, :] = False
                states.append("flatline")
                continue

        states.append("valid")

    row_valid = np.any(ch_valid, axis=1)
    counts: dict[str, int] = {str(k): int(v) for k, v in sorted(Counter(states).items())}
    cov = float(np.mean(row_valid)) if n_t > 0 else 0.0
    return SequenceQualityReport(
        channel_valid=ch_valid,
        row_valid=row_valid,
        quality_states=states,
        reset_mask=reset_mask,
        state_counts=counts,
        valid_coverage=round(cov, 6),
    )
