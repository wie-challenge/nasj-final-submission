"""Unit tests for Phase 4A statistical anomaly detection and evaluation framework."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from nasj_ai.wellness.anomaly.calibration import (
    generate_calibration_scenarios,
    select_calibrated_threshold,
)
from nasj_ai.wellness.anomaly.data import (
    APPROVED_FEATURE_COLUMNS,
    LoadedPhysiologicalSplit,
    PhysiologicalSequence,
    load_physiological_split,
)
from nasj_ai.wellness.anomaly.evaluation import compute_point_metrics
from nasj_ai.wellness.anomaly.events import evaluate_events
from nasj_ai.wellness.anomaly.quality import assess_sequence_quality
from nasj_ai.wellness.anomaly.statistical import (
    EwmaResidualDetector,
    RollingMadDetector,
    RollingZScoreDetector,
)


def _make_synth_seq(n_t: int = 80, *, seed: int = 42) -> PhysiologicalSequence:
    rng = np.random.default_rng(seed)
    feats = np.column_stack(
        [
            0.05 + 0.01 * rng.normal(size=n_t),
            2.0 + 0.05 * rng.normal(size=n_t),
        ]
    )
    return PhysiologicalSequence(
        sequence_id="synth_seq_1",
        participant_id="synth_p1",
        timestamps_ms=np.arange(n_t, dtype=np.int64) * 1000,
        features=feats,
        feature_names=APPROVED_FEATURE_COLUMNS,
        channel_available=np.ones((n_t, 2), dtype=bool),
        signal_quality=["valid"] * n_t,
        is_synthetic_modification=False,
        sampling_frequency_hz=1.0,
    )


def test_evaluation_split_and_feature_allowlist_guards(tmp_path: Path) -> None:
    """Evaluation split must be blocked by default and excluded columns must be rejected."""
    with pytest.raises(PermissionError, match="blocked"):
        load_physiological_split(tmp_path, "evaluation", allow_evaluation=False)

    with pytest.raises(ValueError, match="Excluded columns"):
        load_physiological_split(
            tmp_path,
            "reference",
            feature_allowlist=("heart_rate_est_bpm", "eda_us"),
        )


def test_causality_future_modification_does_not_alter_past_scores() -> None:
    """Modifying future observations must leave all earlier causal scores identical."""
    seq_a = _make_synth_seq(80, seed=7)
    feats_b = seq_a.features.copy()
    feats_b[50:, :] += 25.0
    seq_b = PhysiologicalSequence(
        sequence_id=seq_a.sequence_id,
        participant_id=seq_a.participant_id,
        timestamps_ms=seq_a.timestamps_ms,
        features=feats_b,
        feature_names=seq_a.feature_names,
        channel_available=seq_a.channel_available,
        signal_quality=seq_a.signal_quality,
        is_synthetic_modification=False,
        sampling_frequency_hz=1.0,
    )

    for det in (
        RollingZScoreDetector(window_length_s=30, min_history=10),
        RollingMadDetector(window_length_s=30, min_history=10),
        EwmaResidualDetector(alpha=0.1, min_history=10),
    ):
        out_a = det.score_sequence(seq_a)
        out_b = det.score_sequence(seq_b)
        assert np.array_equal(out_a.score_available[:50], out_b.score_available[:50])
        assert np.allclose(out_a.combined_score[:50], out_b.combined_score[:50], equal_nan=True)


def test_quality_states_flatline_missing_nonfinite_and_gap_reset() -> None:
    """Missing, nonfinite, flatline, and disconnected readings must not produce scores."""
    seq = _make_synth_seq(60)
    feats = seq.features.copy()
    avail = seq.channel_available.copy()
    qual = list(seq.signal_quality)
    ts = seq.timestamps_ms.copy()

    feats[20, :] = np.nan
    avail[21, :] = False
    qual[22] = "disconnected"
    # Flatline from 30..49
    feats[30:50, :] = 1.0
    # Timestamp gap at 52
    ts[52:] += 5000

    mod = PhysiologicalSequence(
        sequence_id="q_test",
        participant_id="p1",
        timestamps_ms=ts,
        features=feats,
        feature_names=seq.feature_names,
        channel_available=avail,
        signal_quality=qual,
        is_synthetic_modification=False,
        sampling_frequency_hz=1.0,
    )
    qr = assess_sequence_quality(mod, flatline_window_s=15)
    assert qr.quality_states[20] == "nonfinite"
    assert qr.quality_states[21] == "missing_data"
    assert qr.quality_states[22] == "sensor_disconnection"
    assert qr.quality_states[45] == "flatline"
    assert bool(qr.reset_mask[52]) is True

    det = RollingMadDetector(window_length_s=30, min_history=10)
    out = det.score_sequence(mod, qr)
    assert not out.score_available[20]
    assert not out.score_available[21]
    assert not out.score_available[22]
    assert not out.score_available[45]
    # After gap reset at 52, min_history=10 must block scoring until 62
    assert not np.any(out.score_available[52:60])


def test_zero_variance_mad_and_single_channel_missing() -> None:
    """Constant history uses floor without div-by-zero; missing channel is not zero-filled."""
    n_t = 30
    feats = np.ones((n_t, 2), dtype=np.float64)
    feats[25, 0] = 5.0
    avail = np.ones((n_t, 2), dtype=bool)
    avail[25, 1] = False  # channel 1 missing at t=25
    seq = PhysiologicalSequence(
        sequence_id="zv",
        participant_id="p1",
        timestamps_ms=np.arange(n_t, dtype=np.int64) * 1000,
        features=feats,
        feature_names=APPROVED_FEATURE_COLUMNS,
        channel_available=avail,
        signal_quality=["valid"] * n_t,
        is_synthetic_modification=False,
        sampling_frequency_hz=1.0,
    )
    det = RollingMadDetector(window_length_s=20, min_history=10, aggregation="mean")
    out = det.score_sequence(seq)
    assert out.score_available[25]
    assert np.isnan(out.per_channel_scores[25, 1])
    assert out.combined_score[25] == pytest.approx(out.per_channel_scores[25, 0])


def test_point_metrics_no_point_adjust_and_event_matching() -> None:
    """Point metrics must not inflate via point-adjustment; event matching handles delay."""
    y_true = np.array([False, False, True, True, True, True, False, False])
    scores = np.array([0.5, 0.5, 1.0, 4.0, 1.0, 1.0, 0.5, 4.0])
    avail = np.ones(8, dtype=bool)
    ts = np.arange(8, dtype=np.int64) * 1000

    pm = compute_point_metrics(y_true=y_true, scores=scores, score_available=avail, threshold=3.0)
    assert pm["tp"] == 1
    assert pm["fn"] == 3
    assert pm["recall"] == 0.25  # No point-adjustment!

    ev = evaluate_events(
        y_true=y_true,
        y_pred=scores >= 3.0,
        timestamps_ms=ts,
        merge_gap_s=1,
        match_tolerance_s=0,
    )
    assert ev["injected_events"] == 1
    assert ev["detected_events"] == 1
    assert ev["unmatched_detected_events"] == 1
    assert ev["mean_detection_delay_s"] == 1.0


def test_calibration_scenario_generation_and_threshold_selection() -> None:
    """Unsupported HR-only scenarios have 0 numerical anomaly labels; threshold respects budget."""
    seq = _make_synth_seq(600)
    cal = LoadedPhysiologicalSplit(
        split_name="calibration",
        sequences=[seq],
        feature_names=APPROVED_FEATURE_COLUMNS,
        lineage=None,  # type: ignore[arg-type]
    )
    # Use a minimal mock lineage object via SimpleNamespace-like attribute
    from types import SimpleNamespace

    cal = LoadedPhysiologicalSplit(
        split_name="calibration",
        sequences=[seq],
        feature_names=APPROVED_FEATURE_COLUMNS,
        lineage=SimpleNamespace(dataset_identity="ppg_dalia_physiological:v0.1.2:b19d82711290"),  # type: ignore[arg-type]
    )
    scenarios = generate_calibration_scenarios(cal, seed=42, segment_len=300)
    hr_only = [s for s in scenarios if s.unsupported_input_only]
    assert len(hr_only) == 1
    assert not np.any(hr_only[0].is_numerical_anomaly)

    sel = select_calibrated_threshold(
        sweep_rows=[
            {
                "threshold": 2.5,
                "point_f1": 0.7,
                "event_recall": 0.9,
                "background_flags_per_hour": 120.0,
            },
            {
                "threshold": 3.5,
                "point_f1": 0.65,
                "event_recall": 0.85,
                "background_flags_per_hour": 40.0,
            },
        ],
        max_background_flags_per_hour=60.0,
    )
    assert sel["selected_threshold"] == 3.5
    assert sel["met_background_budget"] is True


def test_statistical_artifact_v010_if_present() -> None:
    """Verify statistical/v0.1.0 manifest checksums if present locally."""
    rel = Path("models/artifacts/wellness/anomaly/statistical/v0.1.0")
    if not rel.exists():
        pytest.skip("statistical/v0.1.0 not present locally")
    from nasj_ai.wellness.datasets.storage import sha256_file

    m = json.loads((rel / "manifest.json").read_text(encoding="utf-8"))
    for fname, expected in m["file_checksums"].items():
        assert sha256_file(rel / fname) == expected
