"""Unit tests for Phase 4B Kumo-Anomaly adapter, quality splitting, and strict event matching."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from nasj_ai.wellness.anomaly.data import APPROVED_FEATURE_COLUMNS, PhysiologicalSequence
from nasj_ai.wellness.anomaly.kumo_adapter import KumoAnomalyAdapter, verify_kumo_checkpoint
from nasj_ai.wellness.anomaly.kumo_experiment import (
    evaluate_strict_post_onset_events,
    load_kumo_experiment_config,
)
from nasj_ai.wellness.datasets.storage import sha256_file


def _mock_kumo_runner_test_double(
    python_bin: Path, worker_script: Path, payload: dict[str, Any]
) -> dict[str, Any]:
    """Clearly labeled test double simulating Kumo worker JSON output without PyTorch."""
    _ = (python_bin, worker_script)
    segs_out = []
    for seg in payload["segments"]:
        arr = np.asarray(seg, dtype=np.float64)
        # Simple deterministic proxy score for unit-test wiring verification only
        mae = np.mean(np.abs(arr - np.mean(arr, axis=0, keepdims=True)), axis=1)
        segs_out.append(
            {
                "mae": [float(x) for x in mae],
                "native_anomaly": [bool(x > 1.0) for x in mae],
                "elapsed_s": 0.01,
            }
        )
    return {
        "torch_version": "test-double",
        "cuda_available": False,
        "num_threads": 1,
        "total_elapsed_s": 0.01,
        "peak_traced_bytes": 1024,
        "rss_before_bytes": 1024,
        "rss_after_bytes": 1024,
        "segments": segs_out,
    }


def _make_dummy_ckp(tmp_path: Path) -> tuple[Path, Path, str]:
    ckp = tmp_path / "final_model.pth"
    ckp.write_bytes(b"dummy-kumo-checkpoint")
    sha = hashlib.sha256(b"dummy-kumo-checkpoint").hexdigest()
    cfg = tmp_path / "curriculum_medium.yaml"
    cfg.write_text("model:\n  target_dim: 40\n", encoding="utf-8")
    return ckp, cfg, sha


def test_kumo_config_and_checkpoint_tamper_detection(tmp_path: Path) -> None:
    """Config validates cleanly and verify_kumo_checkpoint rejects missing/corrupted files."""
    cfg_path = Path("configs/wellness/anomaly_kumo.yaml")
    if cfg_path.exists():
        cfg = load_kumo_experiment_config(cfg_path)
        assert cfg.default_nsample == 5

    ckp, _, sha = _make_dummy_ckp(tmp_path)
    assert verify_kumo_checkpoint(ckp, sha) == sha

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_kumo_checkpoint(ckp, "0" * 64)

    with pytest.raises(FileNotFoundError):
        verify_kumo_checkpoint(tmp_path / "missing.pth", sha)


def test_kumo_adapter_splits_gaps_and_preserves_timestamps(tmp_path: Path) -> None:
    """Missing/NaN intervals must split segments; short segments remain unavailable."""
    ckp, cfg, sha = _make_dummy_ckp(tmp_path)
    adapter = KumoAnomalyAdapter(
        python_bin=tmp_path / "python",
        worker_script=tmp_path / "worker.py",
        model_path=ckp,
        model_config_path=cfg,
        expected_checkpoint_sha256=sha,
        min_segment_length=50,
        runner_fn=_mock_kumo_runner_test_double,
    )
    assert adapter.execution_mode == "retrospective_batch"

    n_t = 160
    feats = np.ones((n_t, 2), dtype=np.float64)
    feats[:, 1] = np.linspace(1.0, 2.0, n_t)
    avail = np.ones((n_t, 2), dtype=bool)
    # Missing interval [70:85] splits [0:70] (len 70 >= 50) and [85:160] (len 75 >= 50)
    feats[70:85, :] = np.nan
    avail[70:85, :] = False

    seq = PhysiologicalSequence(
        sequence_id="kumo_split_test",
        participant_id="p1",
        timestamps_ms=np.arange(n_t, dtype=np.int64) * 1000,
        features=feats,
        feature_names=APPROVED_FEATURE_COLUMNS,
        channel_available=avail,
        signal_quality=["valid" if i < 70 or i >= 85 else "missing" for i in range(n_t)],
        is_synthetic_modification=False,
        sampling_frequency_hz=1.0,
    )
    out = adapter.score_sequence(seq)
    assert np.all(out.score_available[:70])
    assert not np.any(out.score_available[70:85])
    assert np.all(out.score_available[85:])
    assert np.all(np.isnan(out.combined_score[70:85]))


def test_kumo_adapter_rejects_disallowed_features(tmp_path: Path) -> None:
    """Adapter must reject sequences whose feature_names != APPROVED_FEATURE_COLUMNS."""
    ckp, cfg, sha = _make_dummy_ckp(tmp_path)
    adapter = KumoAnomalyAdapter(
        python_bin=tmp_path / "python",
        worker_script=tmp_path / "worker.py",
        model_path=ckp,
        model_config_path=cfg,
        expected_checkpoint_sha256=sha,
        runner_fn=_mock_kumo_runner_test_double,
    )
    seq = PhysiologicalSequence(
        sequence_id="bad_feat",
        participant_id="p1",
        timestamps_ms=np.arange(10, dtype=np.int64) * 1000,
        features=np.ones((10, 2), dtype=np.float64),
        feature_names=("heart_rate_est_bpm", "eda_us"),
        channel_available=np.ones((10, 2), dtype=bool),
        signal_quality=["valid"] * 10,
        is_synthetic_modification=False,
        sampling_frequency_hz=1.0,
    )
    with pytest.raises(ValueError, match="Unsupported feature_names"):
        adapter.score_sequence(seq)


def test_strict_post_onset_event_matching_excludes_early_flags() -> None:
    """Pre-onset flags must not count as strict post-onset detections."""
    y_true = np.zeros(50, dtype=bool)
    y_true[30:40] = True
    y_pred = np.zeros(50, dtype=bool)
    y_pred[22:25] = True  # Before onset (within 10s tolerance, but pre-onset!)
    ts = np.arange(50, dtype=np.int64) * 1000

    res = evaluate_strict_post_onset_events(
        y_true=y_true, y_pred=y_pred, timestamps_ms=ts, merge_gap_s=5, post_onset_tol_s=10
    )
    assert res["strict_detected_events"] == 0
    assert res["pre_onset_only_events"] == 1
    assert res["strict_event_recall"] == 0.0


def test_kumo_release_v010_if_present() -> None:
    """Verify packaged kumo/v0.1.0 manifest checksums if present locally."""
    rel = Path("models/artifacts/wellness/anomaly/kumo/v0.1.0")
    if not rel.exists():
        pytest.skip("kumo/v0.1.0 not present locally")
    m = json.loads((rel / "manifest.json").read_text(encoding="utf-8"))
    for fname, expected in m["file_checksums"].items():
        assert sha256_file(rel / fname) == expected
