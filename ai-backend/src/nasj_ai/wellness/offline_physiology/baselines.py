"""Research-only deterministic arithmetic from the frozen physiological evaluation."""

import hashlib
from typing import Annotated, Literal

import numpy as np
import numpy.typing as npt
from pydantic import Field

from .features import (
    HISTORY,
    HORIZON,
    Contract,
    Finite,
    FrozenPreprocessing,
    Sha,
    UnavailableWindow,
    ValidatedWindow,
    scale_window,
)
from .runtime import Score

Method = Literal["persistence", "rolling_median_30s", "ewma_alpha_0_1", "linear_trend_30s"]
METHODS: tuple[Method, ...] = (
    "persistence",
    "rolling_median_30s",
    "ewma_alpha_0_1",
    "linear_trend_30s",
)
ALGORITHM_VERSION = "nasj.physiological-baselines/1"
INPUT_SCHEMA = "nasj.kumo-engineered-physiology/1"
LOOKBACK = 30
ALPHA = 0.1
# Use the archived recurrence rather than an algebraically rearranged update.
DECAY = 0.9
MAX_THRESHOLD_BYTES = 4096
Threshold = Annotated[Finite, Field(gt=0)]


class ThresholdValues(Contract):
    persistence: Threshold
    rolling_median_30s: Threshold
    ewma_alpha_0_1: Threshold
    linear_trend_30s: Threshold
    kumo_pretrained: Threshold
    kumo_finetuned_epoch_4: Threshold

    def for_method(self, method: Method) -> float:
        return {
            "persistence": self.persistence,
            "rolling_median_30s": self.rolling_median_30s,
            "ewma_alpha_0_1": self.ewma_alpha_0_1,
            "linear_trend_30s": self.linear_trend_30s,
        }[method]


class ThresholdManifest(Contract):
    protocol_sha256: Sha
    blind_scores_sha256: Sha
    reference_participants: Literal[4]
    reference_scores_per_model: Literal[36]
    quantile: Annotated[Finite, Field(ge=0.95, le=0.95)]
    quantile_method: Literal["higher"]
    comparison: Literal["strictly_greater_than"]
    thresholds: ThresholdValues
    synthetic_events_used: Literal[False]
    production_approved: Literal[False]

    @classmethod
    def from_frozen(cls, raw: bytes, expected_sha256: str) -> "ThresholdManifest":
        if len(raw) > MAX_THRESHOLD_BYTES or hashlib.sha256(raw).hexdigest() != expected_sha256:
            raise ValueError("Frozen threshold identity mismatch")
        return cls.model_validate_json(raw)


def predictions(history: npt.ArrayLike) -> dict[Method, tuple[float, float]]:
    """Predict the latest target using exactly 90 prior scaled HR and EDA pairs."""
    known = np.asarray(history, dtype=np.float64)
    if known.shape != (HISTORY, 2) or not np.isfinite(known).all():
        raise ValueError("Expected 90 finite scaled physiological history pairs")

    recent = known[-LOOKBACK:]
    level = known[0].copy()
    for row in known[1:]:
        level = ALPHA * row + DECAY * level

    coefficients = np.polyfit(np.arange(LOOKBACK, dtype=np.float64), recent, deg=1)
    # Index 29 is the last observed history point; index 39 is the latest target.
    trend = coefficients[0] * (LOOKBACK - 1 + HORIZON) + coefficients[1]
    outputs = (known[-1], np.median(recent, axis=0), level, trend)
    if not all(np.isfinite(value).all() for value in outputs):
        raise ValueError("Non-finite baseline prediction")
    return {
        method: (float(value[0]), float(value[1]))
        for method, value in zip(METHODS, outputs, strict=True)
    }


def score_synthetic_baselines(
    window: ValidatedWindow | UnavailableWindow,
    frozen: FrozenPreprocessing,
    threshold_bytes: bytes,
) -> dict[Method, Score]:
    """Compare synthetic fixtures only. Real research or serving execution is gated separately."""
    if isinstance(window, UnavailableWindow):
        unavailable = Score(
            window.status,
            window.endpoint_s,
            window.scope,
            "|".join(window.reasons),
            window.eda_flatline_diagnostic,
            missing_channels=window.missing_channels,
        )
        return dict.fromkeys(METHODS, unavailable)
    if window.provenance != "synthetic_fixture":
        rejected = Score(
            "REJECTED_INPUT",
            window.endpoint_s,
            window.scope,
            "synthetic_inputs_only",
            window.eda_flatline_diagnostic,
        )
        return dict.fromkeys(METHODS, rejected)

    thresholds = ThresholdManifest.from_frozen(threshold_bytes, frozen.identity.thresholds_sha256)
    scaled = scale_window(window, frozen)
    # Neither a test target nor a motion observation can reach the predictor.
    outputs = predictions(scaled[:HISTORY, :2])
    latest = scaled[-1, :2].astype(np.float64)
    results: dict[Method, Score] = {}
    for method, forecast in outputs.items():
        error = np.abs(np.asarray(forecast, dtype=np.float64) - latest)
        combined = float(error.mean())
        if not np.isfinite(combined):
            raise ValueError("Non-finite baseline residual")
        exceeded = combined > thresholds.thresholds.for_method(method)
        results[method] = Score(
            "THRESHOLD_EXCEEDED" if exceeded else "VALID_RESEARCH_SCORE",
            window.endpoint_s,
            window.scope,
            eda_flatline_diagnostic=window.eda_flatline_diagnostic,
            hr_residual=float(error[0]),
            eda_residual=float(error[1]),
            combined_score=combined,
            threshold_exceeded=exceeded,
        )
    return results
