"""Common anomaly-detector interface and causal statistical baseline detectors."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import numpy as np

from nasj_ai.wellness.anomaly.data import PhysiologicalSequence
from nasj_ai.wellness.anomaly.preprocessing import ReferenceNormalizationParams
from nasj_ai.wellness.anomaly.quality import SequenceQualityReport, assess_sequence_quality

AggregationMode = Literal["max", "mean"]
ExecutionMode = Literal["causal_online", "retrospective_batch"]


@dataclass(frozen=True)
class DetectorScoreOutput:
    """Implementation-independent anomaly score output (shared with future Kumo)."""

    sequence_id: str
    timestamps_ms: np.ndarray  # int64, shape (T,)
    feature_names: tuple[str, ...]
    per_channel_scores: np.ndarray  # float64, shape (T, C), NaN where unavailable
    combined_score: np.ndarray  # float64, shape (T,), NaN where unavailable
    score_available: np.ndarray  # bool, shape (T,)
    quality_states: list[str]
    detector_name: str
    detector_version: str
    execution_mode: ExecutionMode
    config: dict[str, Any]


class AnomalyDetector(Protocol):
    """Common interface for statistical detectors and future NVIDIA Kumo Anomaly."""

    detector_name: str
    detector_version: str
    execution_mode: ExecutionMode

    def score_sequence(
        self,
        seq: PhysiologicalSequence,
        quality: SequenceQualityReport | None = None,
    ) -> DetectorScoreOutput:
        """Score a single physiological sequence without mutating cross-sequence state."""
        ...


def _aggregate_channel_scores(
    per_channel: np.ndarray,
    channel_scored: np.ndarray,
    mode: AggregationMode,
) -> tuple[np.ndarray, np.ndarray]:
    """Aggregate per-channel scores across valid scored channels only (never zero-fill)."""
    n_t = len(per_channel)
    combined = np.full(n_t, np.nan, dtype=np.float64)
    avail = np.any(channel_scored, axis=1)
    for t in range(n_t):
        if not avail[t]:
            continue
        vals = per_channel[t, channel_scored[t]]
        combined[t] = float(np.max(vals) if mode == "max" else np.mean(vals))
    return combined, avail


class RollingZScoreDetector:
    """Baseline A: causal rolling mean and standard deviation Z-score detector."""

    detector_name = "rolling_zscore"
    detector_version = "1.0.0"
    execution_mode: ExecutionMode = "causal_online"

    def __init__(
        self,
        *,
        window_length_s: int = 60,
        min_history: int = 15,
        aggregation: AggregationMode = "max",
        min_std_floor: float = 1e-4,
    ) -> None:
        self.window_length_s = window_length_s
        self.min_history = min_history
        self.aggregation = aggregation
        self.min_std_floor = min_std_floor

    def score_sequence(
        self,
        seq: PhysiologicalSequence,
        quality: SequenceQualityReport | None = None,
    ) -> DetectorScoreOutput:
        qr = quality or assess_sequence_quality(seq)
        n_t, n_c = seq.features.shape
        per_ch = np.full((n_t, n_c), np.nan, dtype=np.float64)
        ch_scored = np.zeros((n_t, n_c), dtype=bool)
        q_states: list[str] = list(qr.quality_states)

        buffers: list[deque[float]] = [deque(maxlen=self.window_length_s) for _ in range(n_c)]

        for t in range(n_t):
            if qr.reset_mask[t]:
                for b in buffers:
                    b.clear()

            for c in range(n_c):
                if not qr.channel_valid[t, c]:
                    continue
                x_t = float(seq.features[t, c])
                buf = buffers[c]
                if len(buf) >= self.min_history:
                    arr = np.asarray(buf, dtype=np.float64)
                    mu = float(np.mean(arr))
                    sd = max(float(np.std(arr)), self.min_std_floor)
                    per_ch[t, c] = abs(x_t - mu) / sd
                    ch_scored[t, c] = True
                # Update state strictly AFTER scoring current observation
                buf.append(x_t)

            if qr.row_valid[t] and not np.any(ch_scored[t]):
                q_states[t] = "insufficient_history"

        combined, avail = _aggregate_channel_scores(per_ch, ch_scored, self.aggregation)
        return DetectorScoreOutput(
            sequence_id=seq.sequence_id,
            timestamps_ms=seq.timestamps_ms,
            feature_names=seq.feature_names,
            per_channel_scores=per_ch,
            combined_score=combined,
            score_available=avail,
            quality_states=q_states,
            detector_name=self.detector_name,
            detector_version=self.detector_version,
            execution_mode=self.execution_mode,
            config={
                "window_length_s": self.window_length_s,
                "min_history": self.min_history,
                "aggregation": self.aggregation,
                "min_std_floor": self.min_std_floor,
            },
        )


class RollingMadDetector:
    """Baseline B: causal rolling median and scaled MAD (1.4826 * MAD) detector."""

    detector_name = "rolling_mad"
    detector_version = "1.0.0"
    execution_mode: ExecutionMode = "causal_online"

    def __init__(
        self,
        *,
        window_length_s: int = 60,
        min_history: int = 15,
        aggregation: AggregationMode = "max",
        min_mad_floor: float = 1e-4,
    ) -> None:
        self.window_length_s = window_length_s
        self.min_history = min_history
        self.aggregation = aggregation
        self.min_mad_floor = min_mad_floor

    def score_sequence(
        self,
        seq: PhysiologicalSequence,
        quality: SequenceQualityReport | None = None,
    ) -> DetectorScoreOutput:
        qr = quality or assess_sequence_quality(seq)
        n_t, n_c = seq.features.shape
        per_ch = np.full((n_t, n_c), np.nan, dtype=np.float64)
        ch_scored = np.zeros((n_t, n_c), dtype=bool)
        q_states: list[str] = list(qr.quality_states)

        buffers: list[deque[float]] = [deque(maxlen=self.window_length_s) for _ in range(n_c)]

        for t in range(n_t):
            if qr.reset_mask[t]:
                for b in buffers:
                    b.clear()

            for c in range(n_c):
                if not qr.channel_valid[t, c]:
                    continue
                x_t = float(seq.features[t, c])
                buf = buffers[c]
                if len(buf) >= self.min_history:
                    arr = np.asarray(buf, dtype=np.float64)
                    med = float(np.median(arr))
                    raw_mad = float(np.median(np.abs(arr - med)))
                    scale = max(1.4826 * raw_mad, self.min_mad_floor)
                    per_ch[t, c] = abs(x_t - med) / scale
                    ch_scored[t, c] = True
                buf.append(x_t)

            if qr.row_valid[t] and not np.any(ch_scored[t]):
                q_states[t] = "insufficient_history"

        combined, avail = _aggregate_channel_scores(per_ch, ch_scored, self.aggregation)
        return DetectorScoreOutput(
            sequence_id=seq.sequence_id,
            timestamps_ms=seq.timestamps_ms,
            feature_names=seq.feature_names,
            per_channel_scores=per_ch,
            combined_score=combined,
            score_available=avail,
            quality_states=q_states,
            detector_name=self.detector_name,
            detector_version=self.detector_version,
            execution_mode=self.execution_mode,
            config={
                "window_length_s": self.window_length_s,
                "min_history": self.min_history,
                "aggregation": self.aggregation,
                "min_mad_floor": self.min_mad_floor,
            },
        )


class EwmaResidualDetector:
    """Baseline C: causal EWMA mean & variance residual detector."""

    detector_name = "ewma_residual"
    detector_version = "1.0.0"
    execution_mode: ExecutionMode = "causal_online"

    def __init__(
        self,
        *,
        alpha: float = 0.1,
        min_history: int = 15,
        aggregation: AggregationMode = "max",
        min_std_floor: float = 1e-4,
    ) -> None:
        if not (0.0 < alpha < 1.0):
            raise ValueError("alpha must be in (0, 1)")
        self.alpha = alpha
        self.min_history = min_history
        self.aggregation = aggregation
        self.min_std_floor = min_std_floor

    def score_sequence(
        self,
        seq: PhysiologicalSequence,
        quality: SequenceQualityReport | None = None,
    ) -> DetectorScoreOutput:
        qr = quality or assess_sequence_quality(seq)
        n_t, n_c = seq.features.shape
        per_ch = np.full((n_t, n_c), np.nan, dtype=np.float64)
        ch_scored = np.zeros((n_t, n_c), dtype=bool)
        q_states: list[str] = list(qr.quality_states)

        warmup_bufs: list[list[float]] = [[] for _ in range(n_c)]
        ewma_mu: list[float | None] = [None] * n_c
        ewma_var: list[float] = [0.0] * n_c

        for t in range(n_t):
            if qr.reset_mask[t]:
                for c in range(n_c):
                    warmup_bufs[c].clear()
                    ewma_mu[c] = None
                    ewma_var[c] = 0.0

            for c in range(n_c):
                if not qr.channel_valid[t, c]:
                    continue
                x_t = float(seq.features[t, c])
                mu_prev = ewma_mu[c]
                if mu_prev is None:
                    warmup_bufs[c].append(x_t)
                    if len(warmup_bufs[c]) >= self.min_history:
                        arr = np.asarray(warmup_bufs[c], dtype=np.float64)
                        ewma_mu[c] = float(np.mean(arr))
                        ewma_var[c] = float(np.var(arr))
                else:
                    sd_prev = max(float(np.sqrt(ewma_var[c])), self.min_std_floor)
                    per_ch[t, c] = abs(x_t - mu_prev) / sd_prev
                    ch_scored[t, c] = True
                    # Causal EWMA state update after scoring
                    diff = x_t - mu_prev
                    ewma_mu[c] = self.alpha * x_t + (1.0 - self.alpha) * mu_prev
                    ewma_var[c] = (1.0 - self.alpha) * (ewma_var[c] + self.alpha * diff * diff)

            if qr.row_valid[t] and not np.any(ch_scored[t]):
                q_states[t] = "insufficient_history"

        combined, avail = _aggregate_channel_scores(per_ch, ch_scored, self.aggregation)
        return DetectorScoreOutput(
            sequence_id=seq.sequence_id,
            timestamps_ms=seq.timestamps_ms,
            feature_names=seq.feature_names,
            per_channel_scores=per_ch,
            combined_score=combined,
            score_available=avail,
            quality_states=q_states,
            detector_name=self.detector_name,
            detector_version=self.detector_version,
            execution_mode=self.execution_mode,
            config={
                "alpha": self.alpha,
                "min_history": self.min_history,
                "aggregation": self.aggregation,
                "min_std_floor": self.min_std_floor,
            },
        )


class MahalanobisBaselineDetector:
    """Baseline D: multivariate regularized Mahalanobis distance fitted on reference split."""

    detector_name = "multivariate_mahalanobis"
    detector_version = "1.0.0"
    execution_mode: ExecutionMode = "causal_online"

    def __init__(self, norm_params: ReferenceNormalizationParams) -> None:
        self.norm_params = norm_params
        self.mean = np.asarray(norm_params.mean, dtype=np.float64)
        self.std = np.asarray(norm_params.std, dtype=np.float64)
        self.cov_inv = np.asarray(norm_params.covariance_inv, dtype=np.float64)

    def score_sequence(
        self,
        seq: PhysiologicalSequence,
        quality: SequenceQualityReport | None = None,
    ) -> DetectorScoreOutput:
        qr = quality or assess_sequence_quality(seq)
        n_t, n_c = seq.features.shape
        per_ch = np.full((n_t, n_c), np.nan, dtype=np.float64)
        combined = np.full(n_t, np.nan, dtype=np.float64)
        avail = np.zeros(n_t, dtype=bool)
        q_states: list[str] = list(qr.quality_states)

        for t in range(n_t):
            if not np.all(qr.channel_valid[t]):
                if qr.row_valid[t]:
                    q_states[t] = "unsupported_channel_combination"
                continue
            z = (seq.features[t] - self.mean) / self.std
            per_ch[t, :] = np.abs(z)
            dist = float(np.sqrt(max(0.0, float(z @ self.cov_inv @ z))))
            combined[t] = dist
            avail[t] = True

        return DetectorScoreOutput(
            sequence_id=seq.sequence_id,
            timestamps_ms=seq.timestamps_ms,
            feature_names=seq.feature_names,
            per_channel_scores=per_ch,
            combined_score=combined,
            score_available=avail,
            quality_states=q_states,
            detector_name=self.detector_name,
            detector_version=self.detector_version,
            execution_mode=self.execution_mode,
            config={
                "reference_dataset_identity": self.norm_params.reference_dataset_identity,
                "reference_num_valid_rows": self.norm_params.reference_num_valid_rows,
            },
        )
