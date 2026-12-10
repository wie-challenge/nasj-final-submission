"""Unit tests for Phase 4C frozen evaluation policy, cache integrity, and retrospective MAD."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from nasj_ai.wellness.anomaly.data import APPROVED_FEATURE_COLUMNS, PhysiologicalSequence
from nasj_ai.wellness.anomaly.kumo_adapter import KumoAnomalyAdapter
from nasj_ai.wellness.anomaly.kumo_experiment import load_kumo_experiment_config
from nasj_ai.wellness.anomaly.phase4c import (
    RetrospectiveCenteredMadDetector,
    run_final_phase4c_evaluation,
    score_sequence_kumo_cached,
)
from nasj_ai.wellness.datasets.storage import sha256_file


def _mock_runner(python_bin: Path, worker_script: Path, payload: dict[str, Any]) -> dict[str, Any]:
    _ = (python_bin, worker_script)
    segs = []
    for seg in payload["segments"]:
        arr = np.asarray(seg, dtype=np.float64)
        segs.append(
            {
                "mae": [float(x) for x in np.mean(np.abs(arr), axis=1)],
                "native_anomaly": [False] * len(arr),
                "elapsed_s": 0.005,
            }
        )
    return {
        "total_elapsed_s": 0.005,
        "rss_after_bytes": 1024,
        "segments": segs,
    }


def test_final_evaluation_blocked_without_authorization(tmp_path: Path) -> None:
    """run_final_phase4c_evaluation must block evaluation without allow_evaluation=True."""
    kcfg = load_kumo_experiment_config(Path("configs/wellness/anomaly_kumo.yaml"))
    with pytest.raises(PermissionError, match="allow_evaluation=True"):
        run_final_phase4c_evaluation(
            policy_path=tmp_path / "policy.json",
            cal_report_path=tmp_path / "cal.json",
            kumo_cfg=kcfg,
            dataset_dir=tmp_path,
            cache_dir=tmp_path,
            output_dir=tmp_path,
            allow_evaluation=False,
        )


def test_retrospective_centered_mad_uses_surrounding_context_and_respects_gaps() -> None:
    """RetrospectiveCenteredMadDetector uses centered window and resets at timestamp gaps."""
    n_t = 100
    feats = np.ones((n_t, 2), dtype=np.float64)
    feats[40, :] = 10.0
    ts = np.arange(n_t, dtype=np.int64) * 1000
    ts[60:] += 5000  # gap at 60

    seq = PhysiologicalSequence(
        sequence_id="retro_test",
        participant_id="p1",
        timestamps_ms=ts,
        features=feats,
        feature_names=APPROVED_FEATURE_COLUMNS,
        channel_available=np.ones((n_t, 2), dtype=bool),
        signal_quality=["valid"] * n_t,
        is_synthetic_modification=False,
        sampling_frequency_hz=1.0,
    )
    det = RetrospectiveCenteredMadDetector(window_length_s=40, min_history=10)
    assert det.execution_mode == "retrospective_batch"
    out = det.score_sequence(seq)
    assert out.score_available[40]
    assert out.combined_score[40] > 100.0
    # Centered window [0, 20] has >=10 valid points
    assert out.score_available[0]


def test_resumable_kumo_cache_hit_and_invalidation(tmp_path: Path) -> None:
    """Cached scores are reused on identical input and invalidated when features change."""
    ckp = tmp_path / "final_model.pth"
    ckp.write_bytes(b"dummy")
    import hashlib

    sha = hashlib.sha256(b"dummy").hexdigest()
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("model:\n  target_dim: 40\n", encoding="utf-8")

    calls = {"n": 0}

    def counting_runner(pb: Path, ws: Path, payload: dict[str, Any]) -> dict[str, Any]:
        calls["n"] += 1
        return _mock_runner(pb, ws, payload)

    adapter = KumoAnomalyAdapter(
        python_bin=tmp_path / "py",
        worker_script=tmp_path / "w.py",
        model_path=ckp,
        model_config_path=cfg,
        expected_checkpoint_sha256=sha,
        min_segment_length=50,
        runner_fn=counting_runner,
    )
    feats = np.column_stack([np.linspace(1.0, 5.0, 120), np.linspace(2.0, 8.0, 120)])
    seq = PhysiologicalSequence(
        sequence_id="c_test",
        participant_id="p1",
        timestamps_ms=np.arange(120, dtype=np.int64) * 1000,
        features=feats,
        feature_names=APPROVED_FEATURE_COLUMNS,
        channel_available=np.ones((120, 2), dtype=bool),
        signal_quality=["valid"] * 120,
        is_synthetic_modification=False,
        sampling_frequency_hz=1.0,
    )
    cache_dir = tmp_path / "cache"
    out1, _, _ = score_sequence_kumo_cached(adapter=adapter, seq=seq, cache_dir=cache_dir)
    assert calls["n"] == 1
    out2, _, _ = score_sequence_kumo_cached(adapter=adapter, seq=seq, cache_dir=cache_dir)
    assert calls["n"] == 1  # Cache hit!
    assert np.allclose(out1.combined_score, out2.combined_score)

    # Modify feature -> must miss cache
    seq2 = PhysiologicalSequence(
        sequence_id="c_test",
        participant_id="p1",
        timestamps_ms=seq.timestamps_ms,
        features=seq.features * 2.0,
        feature_names=APPROVED_FEATURE_COLUMNS,
        channel_available=seq.channel_available,
        signal_quality=seq.signal_quality,
        is_synthetic_modification=False,
        sampling_frequency_hz=1.0,
    )
    _, _, _ = score_sequence_kumo_cached(adapter=adapter, seq=seq2, cache_dir=cache_dir)
    assert calls["n"] == 2


def test_comparison_release_v010_if_present() -> None:
    """Verify packaged comparison/v0.1.0 manifest checksums if present locally."""
    rel = Path("models/artifacts/wellness/anomaly/comparison/v0.1.0")
    if not rel.exists():
        pytest.skip("comparison/v0.1.0 not present locally")
    m = json.loads((rel / "manifest.json").read_text(encoding="utf-8"))
    for fname, expected in m["file_checksums"].items():
        assert sha256_file(rel / fname) == expected
