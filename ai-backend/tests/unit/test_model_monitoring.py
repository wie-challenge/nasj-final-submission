"""Synthetic monitoring scenarios qualify the model-health monitor before any activation."""

from __future__ import annotations

import numpy as np
import pytest

from nasj_ai.mlops.monitoring import (
    ModelHealthWindow,
    ReferenceProfile,
    assert_label_safe,
    assess_model_health,
    build_reference_profile,
    population_stability_index,
    report_to_metrics,
)

CLASSES = ("manual_work_proxy", "other", "stationary_proxy", "walking")
FEATURES = ("accel_mag_mean_g", "gyro_mag_rms_dps")


def _reference_data(rng: np.random.Generator, n: int = 4000) -> tuple[np.ndarray, list[str]]:
    x = np.column_stack([rng.normal(1.0, 0.1, n), rng.normal(30.0, 10.0, n)])
    preds = list(rng.choice(CLASSES, size=n, p=[0.3, 0.2, 0.3, 0.2]))
    return x, preds


@pytest.fixture
def profile() -> ReferenceProfile:
    x, preds = _reference_data(np.random.default_rng(1))
    return build_reference_profile(
        model_name="nasj-wellness-activity-classifier",
        model_version="v0.3.0",
        release_digest="a" * 64,
        feature_names=FEATURES,
        features=x,
        predictions=preds,
        classes=CLASSES,
        abstention_rate=0.05,
        invalid_input_rate=0.0,
    )


def _window(
    profile: ReferenceProfile,
    *,
    seed: int,
    n: int = 1000,
    shift: float = 0.0,
    class_p: tuple[float, ...] = (0.3, 0.2, 0.3, 0.2),
    abstain_p: float = 0.05,
    invalid: int = 0,
    latency: float = 5.0,
) -> ModelHealthWindow:
    rng = np.random.default_rng(seed)
    window = ModelHealthWindow(profile)
    for _ in range(n):
        features = [float(rng.normal(1.0 + shift, 0.1)), float(rng.normal(30.0, 10.0))]
        window.record_inference(
            features,
            str(rng.choice(CLASSES, p=class_p)),
            abstained=bool(rng.random() < abstain_p),
            latency_ms=latency,
        )
    for _ in range(invalid):
        window.record_inference([float("nan"), 1.0], "other", abstained=False, latency_ms=latency)
    return window


def test_no_active_model_is_reported_as_not_monitoring() -> None:
    report = assess_model_health(None)
    assert not report.model_active and report.alerts == ()


def test_stable_traffic_raises_no_alert(profile: ReferenceProfile) -> None:
    report = assess_model_health(_window(profile, seed=2))
    assert report.severity == "ok" and report.recommended_action == "none"


def test_input_shift_is_detected_on_the_right_feature(profile: ReferenceProfile) -> None:
    report = assess_model_health(_window(profile, seed=3, shift=0.3))
    drift = [a for a in report.alerts if a.signal == "input_drift"]
    assert drift and drift[0].detail == "feature accel_mag_mean_g"
    assert report.severity == "critical" and report.recommended_action == "disable_and_review"


def test_sensor_failure_shows_as_invalid_inputs(profile: ReferenceProfile) -> None:
    report = assess_model_health(_window(profile, seed=4, invalid=400))
    assert any(a.signal == "invalid_input_rate" and a.severity == "critical" for a in report.alerts)


def test_prediction_collapse_and_abstention_spike(profile: ReferenceProfile) -> None:
    collapsed = assess_model_health(_window(profile, seed=5, class_p=(0.0, 0.0, 1.0, 0.0)))
    assert any(a.signal == "prediction_drift" for a in collapsed.alerts)
    abstaining = assess_model_health(_window(profile, seed=6, abstain_p=0.4))
    assert any(a.signal == "abstention_rate" for a in abstaining.alerts)


def test_latency_alert(profile: ReferenceProfile) -> None:
    report = assess_model_health(_window(profile, seed=7, latency=250.0))
    assert any(a.signal == "inference_latency_p95_ms" for a in report.alerts)


def test_small_windows_report_insufficient_data(profile: ReferenceProfile) -> None:
    report = assess_model_health(_window(profile, seed=8, n=50, shift=1.0))
    assert report.recommended_action == "insufficient_data"
    assert not any(a.signal == "input_drift" for a in report.alerts)


def test_metrics_carry_only_allowlisted_labels(profile: ReferenceProfile) -> None:
    report = assess_model_health(_window(profile, seed=9, shift=0.3))
    for _, labels, value in report_to_metrics(report):
        assert set(labels) <= {"model_name", "model_version", "signal", "severity"}
        assert np.isfinite(value)
    with pytest.raises(ValueError):
        assert_label_safe({"wearer_ref": "wearer-001"})
    with pytest.raises(ValueError):
        assert_label_safe({"model_name": "someone@example.org"})


def test_psi_basics() -> None:
    assert population_stability_index([0.5, 0.5], [0.5, 0.5]) == pytest.approx(0.0)
    assert population_stability_index([0.5, 0.5], [0.9, 0.1]) > 0.25
    with pytest.raises(ValueError):
        population_stability_index([1.0], [0.5, 0.5])
