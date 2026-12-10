"""Model-health monitoring for an activated model (M06), qualified with synthetic scenarios.

``ModelHealthWindow`` accumulates what a runtime sees over a period (inputs, predictions,
abstentions, invalid inputs, latency). ``assess_model_health`` compares it with the reference
profile stored next to an approved release and raises alerts. Alerts recommend review or the
disable switch in ``nasj_ai.mlops.activation``. Nothing here retrains or promotes a model.

The window keeps only aggregate histograms and counters: no wearer identifiers, timestamps or raw
samples. Metric labels are restricted to an allowlist so identifiers cannot leak into a
metrics backend.

When no model is active, reports say so (``model_active=False``). That is not drift monitoring.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from nasj_ai.schemas.common import StrictModel

Severity = Literal["ok", "warn", "critical"]
ALLOWED_METRIC_LABELS = frozenset({"model_name", "model_version", "signal", "severity"})
_EPS = 1e-4


class FeatureReference(StrictModel):
    name: str
    bin_edges: tuple[float, ...]  # interior edges; len(proportions) == len(bin_edges) + 1
    proportions: tuple[float, ...]


class ReferenceProfile(StrictModel):
    """Built from the release's evaluation data and shipped with the release package."""

    model_name: str
    model_version: str
    release_digest: str
    features: tuple[FeatureReference, ...]
    class_proportions: dict[str, float]
    abstention_rate: float
    invalid_input_rate: float


class HealthThresholds(StrictModel):
    psi_warn: float = 0.1
    psi_critical: float = 0.25
    abstention_increase_warn: float = 0.10
    invalid_rate_warn: float = 0.05
    invalid_rate_critical: float = 0.20
    latency_p95_ms_warn: float = 100.0
    min_inferences: int = 200


def build_reference_profile(
    *,
    model_name: str,
    model_version: str,
    release_digest: str,
    feature_names: Sequence[str],
    features: np.ndarray,
    predictions: Sequence[str],
    classes: Sequence[str],
    abstention_rate: float,
    invalid_input_rate: float,
    bins: int = 10,
) -> ReferenceProfile:
    if features.ndim != 2 or features.shape[1] != len(feature_names):
        raise ValueError("features must be (n_samples, n_features) matching feature_names")
    if not np.all(np.isfinite(features)):
        raise ValueError("reference features must be finite")
    refs: list[FeatureReference] = []
    for j, name in enumerate(feature_names):
        column = features[:, j]
        edges = np.unique(np.quantile(column, np.linspace(0, 1, bins + 1)[1:-1]))
        counts = np.bincount(np.searchsorted(edges, column, side="right"), minlength=len(edges) + 1)
        refs.append(
            FeatureReference(
                name=name,
                bin_edges=tuple(float(e) for e in edges),
                proportions=tuple(float(c) / len(column) for c in counts),
            )
        )
    total = len(predictions)
    return ReferenceProfile(
        model_name=model_name,
        model_version=model_version,
        release_digest=release_digest,
        features=tuple(refs),
        class_proportions={c: sum(p == c for p in predictions) / total for c in classes},
        abstention_rate=abstention_rate,
        invalid_input_rate=invalid_input_rate,
    )


def population_stability_index(expected: Sequence[float], actual: Sequence[float]) -> float:
    if len(expected) != len(actual) or not expected:
        raise ValueError("expected and actual must be non-empty and the same length")
    psi = 0.0
    for e, a in zip(expected, actual, strict=True):
        e2, a2 = max(e, _EPS), max(a, _EPS)
        psi += (a2 - e2) * math.log(a2 / e2)
    return psi


@dataclass
class ModelHealthWindow:
    """Aggregate-only accumulator for one monitoring period."""

    profile: ReferenceProfile
    feature_counts: list[np.ndarray] = field(init=False)
    prediction_counts: dict[str, int] = field(default_factory=dict)
    inferences: int = 0
    abstentions: int = 0
    invalid_inputs: int = 0
    latencies_ms: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.feature_counts = [
            np.zeros(len(f.proportions), dtype=np.int64) for f in self.profile.features
        ]

    def record_invalid_input(self) -> None:
        self.invalid_inputs += 1

    def record_inference(
        self,
        features: Sequence[float],
        prediction: str,
        *,
        abstained: bool,
        latency_ms: float,
    ) -> None:
        if len(features) != len(self.profile.features):
            raise ValueError("feature vector length does not match the reference profile")
        if not all(math.isfinite(v) for v in features):
            self.record_invalid_input()
            return
        for j, (value, ref) in enumerate(zip(features, self.profile.features, strict=True)):
            self.feature_counts[j][int(np.searchsorted(ref.bin_edges, value, side="right"))] += 1
        self.inferences += 1
        if abstained:
            self.abstentions += 1
        else:
            self.prediction_counts[prediction] = self.prediction_counts.get(prediction, 0) + 1
        if len(self.latencies_ms) < 10_000:
            self.latencies_ms.append(latency_ms)


class HealthAlert(StrictModel):
    signal: str
    severity: Severity
    value: float
    threshold: float
    detail: str


class HealthReport(StrictModel):
    model_active: bool
    model_name: str | None
    model_version: str | None
    severity: Severity
    inferences: int
    alerts: tuple[HealthAlert, ...]
    recommended_action: Literal["none", "review", "disable_and_review", "insufficient_data"]


def assess_model_health(
    window: ModelHealthWindow | None,
    thresholds: HealthThresholds | None = None,
) -> HealthReport:
    if window is None:
        return HealthReport(
            model_active=False,
            model_name=None,
            model_version=None,
            severity="ok",
            inferences=0,
            alerts=(),
            recommended_action="none",
        )
    t = thresholds or HealthThresholds()
    profile = window.profile
    alerts: list[HealthAlert] = []
    seen = window.inferences + window.invalid_inputs

    invalid_rate = window.invalid_inputs / seen if seen else 0.0
    if invalid_rate >= t.invalid_rate_warn:
        alerts.append(
            HealthAlert(
                signal="invalid_input_rate",
                severity="critical" if invalid_rate >= t.invalid_rate_critical else "warn",
                value=round(invalid_rate, 6),
                threshold=t.invalid_rate_warn,
                detail="share of inputs rejected before inference (sensor quality)",
            )
        )

    if window.inferences < t.min_inferences:
        return HealthReport(
            model_active=True,
            model_name=profile.model_name,
            model_version=profile.model_version,
            severity=max((a.severity for a in alerts), key=_rank, default="ok"),
            inferences=window.inferences,
            alerts=tuple(alerts),
            recommended_action="insufficient_data" if not alerts else "review",
        )

    for counts, ref in zip(window.feature_counts, profile.features, strict=True):
        actual = (counts / counts.sum()).tolist()
        psi = population_stability_index(ref.proportions, actual)
        if psi >= t.psi_warn:
            alerts.append(
                HealthAlert(
                    signal="input_drift",
                    severity="critical" if psi >= t.psi_critical else "warn",
                    value=round(psi, 6),
                    threshold=t.psi_warn,
                    detail=f"feature {ref.name}",
                )
            )

    answered = sum(window.prediction_counts.values())
    if answered:
        classes = list(profile.class_proportions)
        expected = [profile.class_proportions[c] for c in classes]
        observed = [window.prediction_counts.get(c, 0) / answered for c in classes]
        psi = population_stability_index(expected, observed)
        if psi >= t.psi_warn:
            alerts.append(
                HealthAlert(
                    signal="prediction_drift",
                    severity="critical" if psi >= t.psi_critical else "warn",
                    value=round(psi, 6),
                    threshold=t.psi_warn,
                    detail="predicted class distribution changed",
                )
            )

    abstention = window.abstentions / window.inferences
    if abstention - profile.abstention_rate >= t.abstention_increase_warn:
        alerts.append(
            HealthAlert(
                signal="abstention_rate",
                severity="warn",
                value=round(abstention, 6),
                threshold=round(profile.abstention_rate + t.abstention_increase_warn, 6),
                detail="model abstains much more often than at evaluation",
            )
        )

    if window.latencies_ms:
        p95 = float(np.percentile(window.latencies_ms, 95))
        if p95 >= t.latency_p95_ms_warn:
            alerts.append(
                HealthAlert(
                    signal="inference_latency_p95_ms",
                    severity="warn",
                    value=round(p95, 3),
                    threshold=t.latency_p95_ms_warn,
                    detail="inference latency",
                )
            )

    severity: Severity = max((a.severity for a in alerts), key=_rank, default="ok")
    action: Literal["none", "review", "disable_and_review"] = (
        "disable_and_review" if severity == "critical" else "review" if alerts else "none"
    )
    return HealthReport(
        model_active=True,
        model_name=profile.model_name,
        model_version=profile.model_version,
        severity=severity,
        inferences=window.inferences,
        alerts=tuple(alerts),
        recommended_action=action,
    )


def _rank(severity: Severity) -> int:
    return {"ok": 0, "warn": 1, "critical": 2}[severity]


def assert_label_safe(labels: Mapping[str, str]) -> None:
    unexpected = set(labels) - ALLOWED_METRIC_LABELS
    if unexpected:
        raise ValueError(f"Metric labels not allowed: {sorted(unexpected)}")
    for value in labels.values():
        if len(value) > 64 or "@" in value or "/" in value:
            raise ValueError("Metric label values must be short identifiers without paths")


def report_to_metrics(report: HealthReport) -> list[tuple[str, dict[str, str], float]]:
    """(metric name, labels, value) samples; labels exclude wearer and device identifiers."""
    base = {
        "model_name": report.model_name or "none",
        "model_version": report.model_version or "none",
    }
    samples: list[tuple[str, dict[str, str], float]] = [
        ("nasj_model_active", base, 1.0 if report.model_active else 0.0),
        ("nasj_model_inferences", base, float(report.inferences)),
        ("nasj_model_health_severity", base, float(_rank(report.severity))),
    ]
    for alert in report.alerts:
        samples.append(
            (
                "nasj_model_health_alert_value",
                {**base, "signal": alert.signal, "severity": alert.severity},
                alert.value,
            )
        )
    for _, labels, _ in samples:
        assert_label_safe(labels)
    return samples
