import hashlib
import json
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from nasj_ai.research.archive import Rejected
from nasj_ai.research.kumo_catalog import BATCH, HistoricalLineage
from nasj_ai.research.kumo_history import MODELS
from nasj_ai.research.kumo_mlflow import EXPERIMENT
from nasj_ai.wellness.offline_physiology import baseline_audit as audit
from nasj_ai.wellness.offline_physiology import baselines as b
from nasj_ai.wellness.offline_physiology import features as f
from nasj_ai.wellness.offline_physiology.runtime import Score


@pytest.fixture
def thresholds() -> bytes:
    return json.dumps(
        {
            "protocol_sha256": "a" * 64,
            "blind_scores_sha256": "b" * 64,
            "reference_participants": 4,
            "reference_scores_per_model": 36,
            "quantile": 0.95,
            "quantile_method": "higher",
            "comparison": "strictly_greater_than",
            "thresholds": {
                "persistence": 0.25,
                "rolling_median_30s": 0.125,
                "ewma_alpha_0_1": 0.4,
                "linear_trend_30s": 0.1,
                "kumo_pretrained": 0.2,
                "kumo_finetuned_epoch_4": 0.9,
            },
            "synthetic_events_used": False,
            "production_approved": False,
        }
    ).encode()


@pytest.fixture
def frozen(thresholds: bytes) -> f.FrozenPreprocessing:
    return f.FrozenPreprocessing(
        identity=f.RuntimeIdentity(
            checkpoint_sha256="1" * 64,
            adapter_sha256="2" * 64,
            reconstruction_policy_sha256="3" * 64,
            config_sha256="4" * 64,
            thresholds_sha256=hashlib.sha256(thresholds).hexdigest(),
        ),
        minimum=(50.0, 1.0, 0.0, 0.5, *((0.0,) * 36)),
        maximum=(100.0, 3.0, 0.2, 1.5, *((0.0,) * 36)),
        scale_factor=1.0,
        threshold=0.9,
    )


@pytest.mark.parametrize("value", [0.0, 0.5, 1.0])
def test_constant_history(value: float) -> None:
    result = b.predictions(np.full((90, 2), value, dtype=np.float32))
    assert tuple(result) == b.METHODS
    for pair in result.values():
        assert pair == pytest.approx((value, value), abs=1e-13)


def test_increasing_decreasing_and_independent_ewma() -> None:
    xs = list(range(90))
    history = [(float(x), 3.0 - 2.0 * x) for x in xs]
    result = b.predictions(history)
    assert result["persistence"] == history[89]
    assert result["rolling_median_30s"] == (74.5, -146.0)
    assert result["linear_trend_30s"] == pytest.approx((99, -195), abs=1e-12)
    expected = tuple(
        history[0][ci] * 0.9**89 + sum(history[i][ci] * 0.1 * 0.9 ** (89 - i) for i in range(1, 90))
        for ci in range(2)
    )
    assert result["ewma_alpha_0_1"] == pytest.approx(expected, abs=1e-12)


def test_precise_lookbacks_and_linear_regression() -> None:
    history = np.column_stack((np.arange(90) ** 2, np.arange(90))).astype(np.float64)
    result = b.predictions(history)
    change = history.copy()
    change[59] += 1e4
    moved = b.predictions(change)
    assert all(result[m] == moved[m] for m in b.METHODS if m != "ewma_alpha_0_1")
    assert result["ewma_alpha_0_1"] != moved["ewma_alpha_0_1"]
    assert result["rolling_median_30s"][0] == (74**2 + 75**2) / 2
    # Centered OLS formula independent of numpy.polyfit, evaluated at index 39.
    x = list(range(30))
    y = [i**2 for i in range(60, 90)]
    bar_x, bar_y = sum(x) / 30, sum(y) / 30
    slope = sum((a - bar_x) * (v - bar_y) for a, v in zip(x, y, strict=True))
    slope /= sum((a - bar_x) ** 2 for a in x)
    assert result["linear_trend_30s"][0] == pytest.approx(bar_y + slope * (39 - bar_x), abs=1e-10)


@pytest.mark.parametrize("shape", [(89, 2), (100, 2), (90, 4)])
def test_predictor_rejects_wrong_shape(shape: tuple[int, int]) -> None:
    with pytest.raises(ValueError, match="90 finite"):
        b.predictions(np.ones(shape))


@pytest.mark.parametrize("value", [np.nan, np.inf])
def test_predictor_rejects_invalid_numbers(value: float) -> None:
    history = np.ones((90, 2))
    history[2, 0] = value
    with pytest.raises(ValueError, match="90 finite"):
        b.predictions(history)


def row(i: int, **changes: Any) -> f.Observation:
    return f.Observation.model_validate(
        {
            "timestamp_s": i,
            "participant_key": "p",
            "session_key": "s",
            "hr_bpm": 75.0,
            "eda_us": 2.0,
            "motion_energy_g": 0.1,
            "acc_magnitude_g": 1.0,
            "acc_valid": True,
        }
        | changes
    )


def batch(
    rows: tuple[f.Observation, ...], provenance: Any = "synthetic_fixture"
) -> f.ObservationBatch:
    return f.ObservationBatch.model_validate(
        {
            "schema_version": b.INPUT_SCHEMA,
            "sampling_hz": 1,
            "feature_order": f.FEATURES,
            "units": f.UNITS,
            "time_axis": "aligned_session_relative_seconds",
            "profile": "historical_base",
            "provenance": provenance,
            "calibration": "synthetic_calibrated_eda"
            if provenance == "synthetic_fixture"
            else "calibrated_eda",
            "observations": rows,
        }
    )


def test_frozen_scaling_residuals_and_per_method_thresholds(
    frozen: f.FrozenPreprocessing, thresholds: bytes
) -> None:
    observations = tuple(row(i) for i in range(99)) + (row(99, hr_bpm=87.5, eda_us=2.5),)
    window = f.windows(batch(observations))[0]
    assert isinstance(window, f.ValidatedWindow)
    scaled = f.scale_window(window, frozen)
    assert scaled.dtype == np.float32
    np.testing.assert_array_equal(scaled[-1, :2], (0.75, 0.75))
    out = b.score_synthetic_baselines(window, frozen, thresholds)
    for method, score in out.items():
        assert score.hr_residual == pytest.approx(0.25, abs=1e-12)
        assert score.eda_residual == pytest.approx(0.25, abs=1e-12)
        assert score.combined_score == pytest.approx(0.25, abs=1e-12)
        assert score.threshold_exceeded is (method in {"rolling_median_30s", "linear_trend_30s"})
    assert out["persistence"].combined_score == 0.25
    assert out["persistence"].status == "VALID_RESEARCH_SCORE"


def test_hidden_targets_future_motion_and_boundaries(
    frozen: f.FrozenPreprocessing, thresholds: bytes
) -> None:
    base = tuple(row(i) for i in range(110))

    def score(observations: tuple[f.Observation, ...]) -> dict[b.Method, Score]:
        return b.score_synthetic_baselines(f.windows(batch(observations))[0], frozen, thresholds)

    reference = score(base)
    hidden = base[:90] + tuple(row(i, hr_bpm=99.0, eda_us=2.8) for i in range(90, 99)) + base[99:]
    future = base[:100] + tuple(row(i, hr_bpm=98.0, eda_us=2.7) for i in range(100, 110))
    motion = tuple(row(i, motion_energy_g=0.6, acc_magnitude_g=2) for i in range(110))
    assert score(future) == score(motion) == reference
    changed_hidden = score(hidden)
    assert all(
        (
            changed_hidden[m].hr_residual,
            changed_hidden[m].eda_residual,
            changed_hidden[m].threshold_exceeded,
        )
        == (reference[m].hr_residual, reference[m].eda_residual, reference[m].threshold_exceeded)
        for m in b.METHODS
    )
    # Quality diagnostics inspect the target interval, while predictions cannot.
    assert reference["persistence"].eda_flatline_diagnostic
    assert not changed_hidden["persistence"].eda_flatline_diagnostic
    for changes in ({"session_key": "new-session"}, {"participant_key": "new-participant"}):
        split = base[:60] + tuple(row(i, **changes) for i in range(60, 110))
        for output in f.windows(batch(split)):
            assert isinstance(output, f.UnavailableWindow)
            values = b.score_synthetic_baselines(output, frozen, thresholds)
            assert all(
                x.status == "INSUFFICIENT_DATA" and x.threshold_exceeded is None
                for x in values.values()
            )


@pytest.mark.parametrize("reason", ["invalid", "real"])
def test_unavailable_and_engineered_input_have_no_score(
    frozen: f.FrozenPreprocessing, thresholds: bytes, reason: str
) -> None:
    observations = tuple(row(i) for i in range(99)) + (row(99, acc_valid=reason == "real"),)
    data = batch(observations, "engineered_research" if reason == "real" else "synthetic_fixture")
    output = b.score_synthetic_baselines(f.windows(data)[0], frozen, thresholds)
    assert all(
        r.status == "REJECTED_INPUT" and r.combined_score is None and r.threshold_exceeded is None
        for r in output.values()
    )


def test_threshold_identity_and_operator(frozen: f.FrozenPreprocessing, thresholds: bytes) -> None:
    altered = thresholds.replace(b"strictly_greater_than", b"greater_or_equal")
    with pytest.raises(ValueError, match="identity"):
        b.ThresholdManifest.from_frozen(altered, frozen.identity.thresholds_sha256)
    with pytest.raises(ValidationError):
        b.ThresholdManifest.from_frozen(altered, hashlib.sha256(altered).hexdigest())


def test_altered_baseline_definitions_and_history_mapping() -> None:
    definitions = {
        "predictors": {key: value[2] for key, value in audit.DEFINITIONS.items()},
        "history_seconds": 90,
        "reconstruction_horizon": 10,
        "score_units": "feature_adapter_scaled_units",
        "motion_context_used_by_statistical_models": False,
    }
    audit.validate_definitions(definitions)
    altered = json.loads(json.dumps(definitions))
    altered["predictors"]["ewma_alpha_0_1"]["alpha"] = 0.15
    with pytest.raises(Rejected, match="definitions differ"):
        audit.validate_definitions(altered)

    names = [
        *MODELS,
        "uncertainty",
        *(f"benchmark-{i}" for i in range(6)),
        *(f"ablation-{i}" for i in range(7)),
    ]
    runs = {name: f"{i:032x}" for i, name in enumerate(names)}
    lineage = HistoricalLineage(
        experiment_name="nasj/wellness/physiological-anomaly-detection",
        experiment_id="5",
        batch_identity=BATCH,
        canonical_run_id=runs["kumo_finetuned_epoch_4"],
        evaluation_runs={name: runs[name] for name in MODELS},
        uncertainty_run=runs["uncertainty"],
        resource_runs={name: rid for name, rid in runs.items() if name.startswith("benchmark-")},
        ablation_runs={name: rid for name, rid in runs.items() if name.startswith("ablation-")},
    )
    live = {
        "status": "VERIFIED",
        "experiment": EXPERIMENT,
        "experiment_id": "5",
        "batch_identity": BATCH,
        "runs": runs,
    }
    assert audit.verify_history_association(live, lineage) == runs
    live["runs"] = runs | {"rolling_median_30s": runs["persistence"]}
    with pytest.raises(Rejected, match="association mismatch"):
        audit.verify_history_association(live, lineage)


def test_versioned_baseline_reference_is_research_only() -> None:
    payload = {
        "method": "rolling_median_30s",
        "algorithm_version": b.ALGORITHM_VERSION,
        "input_schema": b.INPUT_SCHEMA,
        "formula": audit.DEFINITIONS["rolling_median_30s"][0],
        "lookback": 30,
        "parameters": {"window": 30},
        "frozen_threshold": "0.01",
        "validation_mean_prediction_ms": "0.005",
        "historical_run_id": "1" * 32,
        "adapter_sha256": "2" * 64,
        "threshold_sha256": "3" * 64,
        "evaluation_evidence_sha256": "4" * 64,
        "benchmark_evidence_sha256": "5" * 64,
        "research_only": True,
        "operational_qualification": "PENDING",
        "future_operational_candidate": True,
    }
    assert audit.BaselineReference.model_validate_json(json.dumps(payload)).research_only
    for override in (
        {"research_only": False},
        {"parameters": {"window": 31}},
        {"operational_qualification": "APPROVED"},
    ):
        with pytest.raises(ValidationError):
            audit.BaselineReference.model_validate_json(json.dumps(payload | override))
