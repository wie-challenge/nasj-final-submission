"""NVIDIA Kumo-Anomaly adapter integrating with the shared AnomalyDetector interface."""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from nasj_ai.wellness.anomaly.data import APPROVED_FEATURE_COLUMNS, PhysiologicalSequence
from nasj_ai.wellness.anomaly.quality import SequenceQualityReport, assess_sequence_quality
from nasj_ai.wellness.anomaly.statistical import DetectorScoreOutput, ExecutionMode


def _default_subprocess_runner(
    python_bin: Path,
    worker_script: Path,
    payload: dict[str, Any],
) -> dict[str, Any]:
    if not python_bin.exists():
        raise FileNotFoundError(f"Isolated Kumo Python not found: {python_bin}")
    if not worker_script.exists():
        raise FileNotFoundError(f"Kumo worker script not found: {worker_script}")
    proc = subprocess.run(
        [str(python_bin), str(worker_script)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
    )
    return dict(json.loads(proc.stdout))


def verify_kumo_checkpoint(checkpoint_path: Path, expected_sha256: str) -> str:
    """Verify local Kumo checkpoint SHA-256 before running inference."""
    if not checkpoint_path.exists():
        raise FileNotFoundError(f"Missing Kumo checkpoint: {checkpoint_path}")
    actual = hashlib.sha256(checkpoint_path.read_bytes()).hexdigest()
    if actual != expected_sha256:
        raise ValueError(
            f"Kumo checkpoint SHA-256 mismatch: expected {expected_sha256}, got {actual}"
        )
    return actual


class KumoAnomalyAdapter:
    """Adapter running pretrained NVIDIA Kumo-Anomaly via isolated subprocess."""

    detector_name = "kumo_anomaly"
    detector_version = "1.0.1"
    execution_mode: ExecutionMode = "retrospective_batch"

    def __init__(
        self,
        *,
        python_bin: Path,
        worker_script: Path,
        model_path: Path,
        model_config_path: Path,
        expected_checkpoint_sha256: str,
        nsample: int = 5,
        threshold_strategy: str = "scs",
        seed: int = 42,
        min_segment_length: int = 100,
        runner_fn: Callable[[Path, Path, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.python_bin = python_bin
        self.worker_script = worker_script
        self.model_path = model_path
        self.model_config_path = model_config_path
        self.checkpoint_sha256 = verify_kumo_checkpoint(model_path, expected_checkpoint_sha256)
        self.nsample = nsample
        self.threshold_strategy = threshold_strategy
        self.seed = seed
        self.min_segment_length = min_segment_length
        self._runner = runner_fn or _default_subprocess_runner
        self.last_run_meta: dict[str, Any] = {}
        self.last_native_flags: np.ndarray | None = None

    def score_sequence(
        self,
        seq: PhysiologicalSequence,
        quality: SequenceQualityReport | None = None,
    ) -> DetectorScoreOutput:
        """Score valid contiguous segments with Kumo without passing NaNs or joining gaps."""
        if tuple(seq.feature_names) != APPROVED_FEATURE_COLUMNS:
            raise ValueError(f"Unsupported feature_names: {seq.feature_names}")

        qr = quality or assess_sequence_quality(seq)
        n_t, n_c = seq.features.shape
        both_valid = np.all(qr.channel_valid, axis=1)

        # Split into contiguous valid segments with no timestamp gaps
        segments_idx: list[tuple[int, int]] = []
        cur_start: int | None = None
        for t in range(n_t):
            gap_reset = t > 0 and bool(qr.reset_mask[t])
            if gap_reset and cur_start is not None:
                segments_idx.append((cur_start, t))
                cur_start = None
            if both_valid[t]:
                if cur_start is None:
                    cur_start = t
            else:
                if cur_start is not None:
                    segments_idx.append((cur_start, t))
                    cur_start = None
        if cur_start is not None:
            segments_idx.append((cur_start, n_t))

        eligible_segs = [(s, e) for s, e in segments_idx if (e - s) >= self.min_segment_length]
        combined = np.full(n_t, np.nan, dtype=np.float64)
        per_ch = np.full((n_t, n_c), np.nan, dtype=np.float64)
        avail = np.zeros(n_t, dtype=bool)
        native_flags = np.zeros(n_t, dtype=bool)
        q_states: list[str] = list(qr.quality_states)

        if eligible_segs:
            payload = {
                "model_path": str(self.model_path),
                "model_config_path": str(self.model_config_path),
                "seed": self.seed,
                "nsample": self.nsample,
                "threshold_strategy": self.threshold_strategy,
                "feature_names": list(seq.feature_names),
                "segments": [seq.features[s:e].tolist() for s, e in eligible_segs],
            }
            resp = self._runner(self.python_bin, self.worker_script, payload)
            self.last_run_meta = {k: v for k, v in resp.items() if k != "segments"}
            for (s, e), seg_out in zip(eligible_segs, resp["segments"], strict=True):
                mae = np.asarray(seg_out["mae"], dtype=np.float64)
                nfl = np.asarray(seg_out["native_anomaly"], dtype=bool)
                if len(mae) != (e - s):
                    raise ValueError(f"Kumo segment length mismatch: {len(mae)} != {e - s}")
                combined[s:e] = mae
                avail[s:e] = True
                native_flags[s:e] = nfl

        for t in range(n_t):
            if qr.row_valid[t] and not avail[t]:
                q_states[t] = "insufficient_history"

        self.last_native_flags = native_flags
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
                "nsample": self.nsample,
                "threshold_strategy": self.threshold_strategy,
                "seed": self.seed,
                "checkpoint_sha256": self.checkpoint_sha256,
                "min_segment_length": self.min_segment_length,
            },
        )
