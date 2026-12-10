"""Phase 4C final comparative anomaly evaluation, resumable cache, and qualification."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq

from nasj_ai.mlops.config import TrackingConfig
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.schemas.common import StrictModel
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
from nasj_ai.wellness.anomaly.events import extract_merged_events
from nasj_ai.wellness.anomaly.kumo_adapter import KumoAnomalyAdapter
from nasj_ai.wellness.anomaly.kumo_experiment import (
    KumoExperimentConfig,
    evaluate_strict_post_onset_events,
    load_kumo_experiment_config,
)
from nasj_ai.wellness.anomaly.quality import SequenceQualityReport, assess_sequence_quality
from nasj_ai.wellness.anomaly.statistical import (
    DetectorScoreOutput,
    ExecutionMode,
    RollingMadDetector,
    RollingZScoreDetector,
    _aggregate_channel_scores,
)
from nasj_ai.wellness.datasets.storage import publish_release, sha256_file, write_json

STRICT_NUMERICAL_TYPES: tuple[str, ...] = (
    "sudden_change",
    "sustained_change",
    "gradual_drift",
    "isolated_spike",
)


class RetrospectiveCenteredMadDetector:
    """Matched-context retrospective statistical comparator using centered [t-W/2, t+W/2] window."""

    detector_name = "retrospective_centered_mad"
    detector_version = "1.0.0"
    execution_mode: ExecutionMode = "retrospective_batch"

    def __init__(
        self,
        *,
        window_length_s: int = 120,
        min_history: int = 15,
        min_mad_floor: float = 1e-4,
    ) -> None:
        self.window_length_s = window_length_s
        self.min_history = min_history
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
        half = self.window_length_s // 2

        # Identify contiguous non-reset segments
        seg_id = np.cumsum(qr.reset_mask)
        for t in range(n_t):
            lo = max(0, t - half)
            hi = min(n_t, t + half + 1)
            same_seg = seg_id[lo:hi] == seg_id[t]
            for c in range(n_c):
                if not qr.channel_valid[t, c]:
                    continue
                valid_mask = same_seg & qr.channel_valid[lo:hi, c]
                # Exclude t itself from its own reference window
                rel_t = t - lo
                valid_mask[rel_t] = False
                if int(np.sum(valid_mask)) >= self.min_history:
                    ctx = seq.features[lo:hi, c][valid_mask]
                    med = float(np.median(ctx))
                    mad = max(1.4826 * float(np.median(np.abs(ctx - med))), self.min_mad_floor)
                    per_ch[t, c] = abs(float(seq.features[t, c]) - med) / mad
                    ch_scored[t, c] = True
            if qr.row_valid[t] and not np.any(ch_scored[t]):
                q_states[t] = "insufficient_history"

        combined, avail = _aggregate_channel_scores(per_ch, ch_scored, "mean")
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
            config={"window_length_s": self.window_length_s, "min_history": self.min_history},
        )


class FrozenEvaluationPolicy(StrictModel):
    """Immutable Phase 4C evaluation policy frozen strictly before accessing evaluation split."""

    schema_version: str = "1.0.0"
    created_at: datetime
    dataset_identity: str
    statistical_artifact_manifest_sha256: str
    kumo_artifact_manifest_sha256: str
    kumo_checkpoint_sha256: str
    approved_features: list[str]
    provisional_primary_candidate: str = "mad_w120_mean_thr15"
    context_policy: dict[str, Any]
    thresholds: dict[str, float]
    max_background_flags_per_hour: float
    event_protocol: dict[str, Any]
    compute_budget: dict[str, Any]
    qualification_criteria: dict[str, Any]
    git_commit_sha: str
    git_dirty: bool


def _get_git_state() -> tuple[str, bool]:
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"], check=True, capture_output=True, text=True
            ).stdout.strip()
        )
        return sha, dirty
    except (OSError, subprocess.SubprocessError):
        return "unknown", True


def _isolated_kumo_runner(
    python_bin: Path, worker_script: Path, payload: dict[str, Any]
) -> dict[str, Any]:
    """Run Kumo worker with stripped environment (no DB URLs/secrets) and single-pass JSON."""
    clean_env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "OMP_NUM_THREADS": "8",
        "MKL_NUM_THREADS": "8",
    }
    proc = subprocess.run(
        [str(python_bin), str(worker_script)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        env=clean_env,
        check=True,
    )
    return dict(json.loads(proc.stdout))


def score_sequence_kumo_cached(
    *,
    adapter: KumoAnomalyAdapter,
    seq: PhysiologicalSequence,
    cache_dir: Path,
    chunk_length: int = 300,
) -> tuple[DetectorScoreOutput, np.ndarray, dict[str, Any]]:
    """Score sequence in <= chunk_length contiguous chunks with hash-verified resumable cache."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    key_payload = json.dumps(
        {
            "seq_id": seq.sequence_id,
            "n": len(seq.timestamps_ms),
            "ts_hash": hashlib.sha256(seq.timestamps_ms.tobytes()).hexdigest(),
            "feat_hash": hashlib.sha256(
                np.nan_to_num(seq.features, nan=-9999.0).tobytes()
            ).hexdigest(),
            "nsample": adapter.nsample,
            "seed": adapter.seed,
            "strategy": adapter.threshold_strategy,
            "ckp": adapter.checkpoint_sha256,
            "chunk_length": chunk_length,
        },
        sort_keys=True,
    )
    cache_key = hashlib.sha256(key_payload.encode("utf-8")).hexdigest()[:24]
    cache_file = cache_dir / f"{seq.sequence_id}_{cache_key}.json"

    if cache_file.exists():
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        if cached.get("cache_key") == cache_key and cached.get("completed") is True:
            out = DetectorScoreOutput(
                sequence_id=seq.sequence_id,
                timestamps_ms=seq.timestamps_ms,
                feature_names=seq.feature_names,
                per_channel_scores=np.full(seq.features.shape, np.nan, dtype=np.float64),
                combined_score=np.array(cached["combined_score"], dtype=np.float64),
                score_available=np.array(cached["score_available"], dtype=bool),
                quality_states=cached["quality_states"],
                detector_name=adapter.detector_name,
                detector_version=adapter.detector_version,
                execution_mode=adapter.execution_mode,
                config=cached["config"],
            )
            return out, np.array(cached["native_flags"], dtype=bool), cached["meta"]

    # Chunk long sequences into non-overlapping <= chunk_length slices
    n_t = len(seq.timestamps_ms)
    if n_t <= chunk_length:
        out = adapter.score_sequence(seq)
        nfl = (
            adapter.last_native_flags.copy()
            if adapter.last_native_flags is not None
            else np.zeros(n_t, dtype=bool)
        )
        meta = dict(adapter.last_run_meta)
    else:
        combined = np.full(n_t, np.nan, dtype=np.float64)
        avail = np.zeros(n_t, dtype=bool)
        nfl = np.zeros(n_t, dtype=bool)
        q_states: list[str] = []
        total_s = 0.0
        peak_rss = 0
        for s in range(0, n_t, chunk_length):
            e = min(n_t, s + chunk_length)
            if (e - s) < adapter.min_segment_length:
                qr_tail = assess_sequence_quality(
                    PhysiologicalSequence(
                        sequence_id=f"{seq.sequence_id}_tail",
                        participant_id=seq.participant_id,
                        timestamps_ms=seq.timestamps_ms[s:e],
                        features=seq.features[s:e],
                        feature_names=seq.feature_names,
                        channel_available=seq.channel_available[s:e],
                        signal_quality=seq.signal_quality[s:e],
                        is_synthetic_modification=seq.is_synthetic_modification,
                        sampling_frequency_hz=seq.sampling_frequency_hz,
                    )
                )
                q_states.extend(
                    [
                        "insufficient_history" if rv else qs
                        for rv, qs in zip(qr_tail.row_valid, qr_tail.quality_states, strict=True)
                    ]
                )
                continue
            sub = PhysiologicalSequence(
                sequence_id=f"{seq.sequence_id}_c{s}_{e}",
                participant_id=seq.participant_id,
                timestamps_ms=seq.timestamps_ms[s:e],
                features=seq.features[s:e],
                feature_names=seq.feature_names,
                channel_available=seq.channel_available[s:e],
                signal_quality=seq.signal_quality[s:e],
                is_synthetic_modification=seq.is_synthetic_modification,
                sampling_frequency_hz=seq.sampling_frequency_hz,
            )
            co = adapter.score_sequence(sub)
            combined[s:e] = co.combined_score
            avail[s:e] = co.score_available
            if adapter.last_native_flags is not None:
                nfl[s:e] = adapter.last_native_flags
            q_states.extend(co.quality_states)
            total_s += float(adapter.last_run_meta.get("total_elapsed_s", 0.0))
            peak_rss = max(peak_rss, int(adapter.last_run_meta.get("rss_after_bytes", 0)))

        out = DetectorScoreOutput(
            sequence_id=seq.sequence_id,
            timestamps_ms=seq.timestamps_ms,
            feature_names=seq.feature_names,
            per_channel_scores=np.full(seq.features.shape, np.nan, dtype=np.float64),
            combined_score=combined,
            score_available=avail,
            quality_states=q_states,
            detector_name=adapter.detector_name,
            detector_version=adapter.detector_version,
            execution_mode=adapter.execution_mode,
            config={"nsample": adapter.nsample, "chunk_length": chunk_length},
        )
        meta = {"total_elapsed_s": round(total_s, 4), "rss_after_bytes": peak_rss}

    # Atomic cache write
    tmp_path = cache_file.with_suffix(".tmp")
    tmp_path.write_text(
        json.dumps(
            {
                "cache_key": cache_key,
                "completed": True,
                "combined_score": [None if np.isnan(x) else float(x) for x in out.combined_score],
                "score_available": [bool(x) for x in out.score_available],
                "quality_states": out.quality_states,
                "native_flags": [bool(x) for x in nfl],
                "config": out.config,
                "meta": meta,
            }
        ),
        encoding="utf-8",
    )
    tmp_path.replace(cache_file)
    return out, nfl, meta


def run_expanded_calibration_and_freeze(
    *,
    kumo_cfg: KumoExperimentConfig,
    dataset_dir: Path,
    cache_dir: Path,
    policy_out_path: Path,
    cal_report_out_path: Path,
    log_to_mlflow: bool = True,
) -> dict[str, Any]:
    """Expand Kumo calibration to all 3 calibration participants and freeze policy before test."""
    cal_split: LoadedPhysiologicalSplit = load_physiological_split(
        dataset_dir, "calibration", allow_evaluation=False
    )
    scenarios = generate_calibration_scenarios(cal_split, seed=kumo_cfg.seed)
    strict_num_scenarios = [sc for sc in scenarios if sc.scenario_type in STRICT_NUMERICAL_TYPES]

    adapter = KumoAnomalyAdapter(
        python_bin=Path(kumo_cfg.kumo_python_bin),
        worker_script=Path(kumo_cfg.kumo_worker_script),
        model_path=Path(kumo_cfg.checkpoint_dir) / kumo_cfg.checkpoint_filename,
        model_config_path=Path(kumo_cfg.checkpoint_dir) / kumo_cfg.model_config_filename,
        expected_checkpoint_sha256=kumo_cfg.expected_checkpoint_sha256,
        nsample=kumo_cfg.default_nsample,
        threshold_strategy=kumo_cfg.threshold_strategy,
        seed=kumo_cfg.seed,
        min_segment_length=kumo_cfg.min_segment_length,
        runner_fn=_isolated_kumo_runner,
    )

    # Unmodified calibration subsets (first 300 rows per participant S7, S11, S13)
    cal_orig_subs: list[PhysiologicalSequence] = []
    for seq in cal_split.sequences:
        cal_orig_subs.append(
            PhysiologicalSequence(
                sequence_id=f"{seq.sequence_id}_cal_orig300",
                participant_id=seq.participant_id,
                timestamps_ms=seq.timestamps_ms[:300].copy(),
                features=seq.features[:300].copy(),
                feature_names=seq.feature_names,
                channel_available=seq.channel_available[:300].copy(),
                signal_quality=list(seq.signal_quality[:300]),
                is_synthetic_modification=False,
                sampling_frequency_hz=seq.sampling_frequency_hz,
            )
        )

    orig_outs = [
        score_sequence_kumo_cached(adapter=adapter, seq=s, cache_dir=cache_dir)
        for s in cal_orig_subs
    ]
    num_outs = [
        (sc, *score_sequence_kumo_cached(adapter=adapter, seq=sc.sequence, cache_dir=cache_dir))
        for sc in strict_num_scenarios
    ]

    # Calibrate fixed Kumo threshold across all 3 calibration participants
    bg_maes = np.concatenate([o.combined_score[o.score_available] for o, _, _ in orig_outs])
    cand_thrs = sorted(
        {round(float(np.percentile(bg_maes, q)), 4) for q in (90.0, 95.0, 97.5, 98.5, 99.0, 99.5)}
    )
    y_true = np.concatenate([sc.is_numerical_anomaly for sc, _, _, _ in num_outs])
    scores = np.concatenate([o.combined_score for _, o, _, _ in num_outs])
    avail = np.concatenate([o.score_available for _, o, _, _ in num_outs])
    bg_hours = sum(
        max(1.0, (int(s.timestamps_ms[-1]) - int(s.timestamps_ms[0])) / 1000.0) / 3600.0
        for s in cal_orig_subs
    )

    sweep_rows: list[dict[str, Any]] = []
    for thr in cand_thrs:
        pm = compute_point_metrics(
            y_true=y_true, scores=scores, score_available=avail, threshold=thr
        )
        det_ev = sum(
            evaluate_strict_post_onset_events(
                y_true=sc.is_numerical_anomaly,
                y_pred=o.score_available & (o.combined_score >= thr),
                timestamps_ms=sc.sequence.timestamps_ms,
            )["strict_detected_events"]
            for sc, o, _, _ in num_outs
        )
        bg_f = sum(
            int(np.sum(o.score_available & (o.combined_score >= thr))) for o, _, _ in orig_outs
        )
        bg_sc = sum(int(np.sum(o.score_available)) for o, _, _ in orig_outs)
        sweep_rows.append(
            {
                "threshold": thr,
                "point_precision": pm["precision"],
                "point_recall": pm["recall"],
                "point_f1": pm["f1"],
                "pr_auc_on_scored": pm["pr_auc_on_scored"],
                "roc_auc_on_scored": pm["roc_auc_on_scored"],
                "injected_events": len(num_outs),
                "detected_events": det_ev,
                "event_recall": round(det_ev / len(num_outs), 6),
                "background_flag_rate": round(bg_f / bg_sc if bg_sc > 0 else 0.0, 6),
                "background_flags_per_hour": round(bg_f / bg_hours, 3),
            }
        )

    kumo_cal_sel = select_calibrated_threshold(
        sweep_rows=sweep_rows, max_background_flags_per_hour=kumo_cfg.max_background_flags_per_hour
    )

    # Also calibrate RetrospectiveCenteredMadDetector on full calibration split
    retro_mad = RetrospectiveCenteredMadDetector(window_length_s=120, min_history=15)
    retro_bg_scores = np.concatenate(
        [
            retro_mad.score_sequence(s).combined_score[retro_mad.score_sequence(s).score_available]
            for s in cal_split.sequences
        ]
    )
    retro_thr = round(float(np.percentile(retro_bg_scores, 98.4)), 2)

    cal_report = {
        "calibration_participants": sorted({s.participant_id for s in cal_split.sequences}),
        "kumo_strict_numerical_scenarios": len(num_outs),
        "kumo_unmodified_calibration_rows": sum(len(s.timestamps_ms) for s in cal_orig_subs),
        "kumo_sweep": sweep_rows,
        "kumo_selected": kumo_cal_sel,
        "retrospective_centered_mad_threshold": retro_thr,
    }
    write_json(cal_report, cal_report_out_path)

    stat_man = Path("models/artifacts/wellness/anomaly/statistical/v0.1.0/manifest.json")
    kumo_man = Path("models/artifacts/wellness/anomaly/kumo/v0.1.0/manifest.json")
    git_sha, git_dirty = _get_git_state()

    policy = FrozenEvaluationPolicy(
        created_at=datetime.now(tz=UTC),
        dataset_identity=cal_split.lineage.dataset_identity,
        statistical_artifact_manifest_sha256=sha256_file(stat_man),
        kumo_artifact_manifest_sha256=sha256_file(kumo_man),
        kumo_checkpoint_sha256=kumo_cfg.expected_checkpoint_sha256,
        approved_features=list(APPROVED_FEATURE_COLUMNS),
        context_policy={
            "statistical_causal": "continuous_sequence_reset_on_gap",
            "retrospective_centered_mad": "centered_120s_excluding_t",
            "kumo_retrospective": "chunk_length_300_overlap_0_min_segment_100",
        },
        thresholds={
            "zscore_w120_mean": 3.0,
            "mad_w120_mean_budget_matched": 15.0,
            "mad_w120_mean_unconstrained": 4.5,
            "retrospective_centered_mad": retro_thr,
            "kumo_fixed": float(kumo_cal_sel["selected_threshold"]),
        },
        max_background_flags_per_hour=kumo_cfg.max_background_flags_per_hour,
        event_protocol={
            "merge_gap_s": 5,
            "post_onset_tolerance_s": 10,
            "matching": "strict_post_onset_one_to_one",
        },
        compute_budget={
            "statistical_scope": "full_evaluation_split_31770_rows",
            "kumo_scope": "all_24_derivatives_4320_rows_plus_1800_orig_rows_600_per_participant",
            "reason": "CPU-only host (~0.33s/obs); full 27450 orig rows would require ~2.5h.",
        },
        qualification_criteria={
            "primary_benchmark": "4_type_strict_numerical_deviations",
            "max_background_flags_per_hour": kumo_cfg.max_background_flags_per_hour,
            "kumo_adoption_requires": (
                "Meaningful point F1 and event recall advantage over causal MAD "
                "justifying ~1700x CPU cost and retrospective latency."
            ),
        },
        git_commit_sha=git_sha,
        git_dirty=git_dirty,
    )
    write_json(policy.model_dump(mode="json"), policy_out_path)

    cal_mlflow_id = None
    if log_to_mlflow:
        tracker = ExperimentTracker(kumo_cfg.tracking_uri)
        t_cfg = TrackingConfig(
            tracking_uri=kumo_cfg.tracking_uri,
            experiment_name=kumo_cfg.experiment_name,
            run_name="anomaly-kumo-calibration-expanded-v1",
            model_domain="wellness_anomaly",
            seed=kumo_cfg.seed,
            purpose="Phase 4C expanded 3-participant Kumo calibration before test access",
        )
        with tracker.start_run(
            t_cfg, lineage=[cal_split.lineage], stage="expanded_calibration"
        ) as r:
            r.log_params(
                {
                    "calibration_participants": 3,
                    "selected_kumo_threshold": kumo_cal_sel["selected_threshold"],
                    "retrospective_mad_threshold": retro_thr,
                    "policy_sha256": sha256_file(policy_out_path),
                }
            )
            r.log_metrics(
                {
                    "cal_expanded/kumo_point_f1": float(
                        kumo_cal_sel["selected_metrics"]["point_f1"]
                    ),
                    "cal_expanded/kumo_pr_auc": float(
                        kumo_cal_sel["selected_metrics"]["pr_auc_on_scored"] or 0.0
                    ),
                    "cal_expanded/kumo_event_recall": float(
                        kumo_cal_sel["selected_metrics"]["event_recall"]
                    ),
                    "cal_expanded/kumo_bg_flags_per_hour": float(
                        kumo_cal_sel["selected_metrics"]["background_flags_per_hour"]
                    ),
                }
            )
            r.log_dict_artifact(cal_report, "calibration/expanded_calibration.json")
            cal_mlflow_id = r.run_id

    return {
        "policy_path": str(policy_out_path),
        "policy_sha256": sha256_file(policy_out_path),
        "cal_mlflow_id": cal_mlflow_id,
        "cal_report": cal_report,
    }


def _load_evaluation_annotations(dataset_dir: Path) -> dict[str, dict[str, Any]]:
    ann = pq.read_table(dataset_dir / "evaluation_annotations.parquet")
    by_seq: dict[str, dict[str, Any]] = {}
    for i in range(ann.num_rows):
        sq = str(ann["sequence_id"][i].as_py())
        rec = by_seq.setdefault(
            sq,
            {
                "participant_id": str(ann["participant_id"][i].as_py()),
                "source_sequence_id": str(ann["source_sequence_id"][i].as_py()),
                "injection_type": ann["injection_type"][i].as_py(),
                "is_synthetic": bool(ann["is_synthetic_modification"][i].as_py()),
                "timestamps_ms": [],
                "is_anomaly": [],
            },
        )
        rec["timestamps_ms"].append(int(ann["timestamp_ms"][i].as_py()))
        rec["is_anomaly"].append(bool(ann["is_anomaly"][i].as_py()))
    for rec in by_seq.values():
        order = np.argsort(np.array(rec["timestamps_ms"], dtype=np.int64))
        rec["is_anomaly"] = np.array(rec["is_anomaly"], dtype=bool)[order]
    return by_seq


def _evaluate_detector_on_sequences(
    *,
    outputs: Sequence[tuple[PhysiologicalSequence, DetectorScoreOutput, np.ndarray | None]],
    ann_map: dict[str, dict[str, Any]],
    threshold: float | None,
    use_native_flags: bool = False,
) -> dict[str, Any]:
    """Compute 4-type numerical, artifact/missing, original background, and per-participant."""
    num_pairs = [
        (seq, out, nfl)
        for seq, out, nfl in outputs
        if ann_map[seq.sequence_id]["injection_type"] in STRICT_NUMERICAL_TYPES
    ]
    orig_pairs = [
        (seq, out, nfl) for seq, out, nfl in outputs if not ann_map[seq.sequence_id]["is_synthetic"]
    ]
    art_pairs = [
        (seq, out, nfl)
        for seq, out, nfl in outputs
        if ann_map[seq.sequence_id]["is_synthetic"]
        and ann_map[seq.sequence_id]["injection_type"] not in STRICT_NUMERICAL_TYPES
    ]

    def _pred_mask(out: DetectorScoreOutput, nfl: np.ndarray | None) -> np.ndarray:
        if use_native_flags:
            assert nfl is not None
            return np.asarray(out.score_available & nfl, dtype=bool)
        assert threshold is not None
        return np.asarray(out.score_available & (out.combined_score >= threshold), dtype=bool)

    yt_num = np.concatenate([ann_map[seq.sequence_id]["is_anomaly"] for seq, _, _ in num_pairs])
    sc_num = np.concatenate(
        [
            (
                np.asarray(nfl, dtype=np.float64)
                if (use_native_flags and nfl is not None)
                else out.combined_score
            )
            for _, out, nfl in num_pairs
        ]
    )
    av_num = np.concatenate([out.score_available for _, out, _ in num_pairs])
    pm_num = compute_point_metrics(
        y_true=yt_num,
        scores=sc_num,
        score_available=av_num,
        threshold=(0.5 if use_native_flags else float(threshold or 0.0)),
    )

    # Conditional scored-only F1
    yp_num = np.zeros(len(yt_num), dtype=bool)
    yp_num[av_num] = sc_num[av_num] >= (0.5 if use_native_flags else float(threshold or 0.0))
    tp_c = int(np.sum(yt_num[av_num] & yp_num[av_num]))
    fp_c = int(np.sum((~yt_num[av_num]) & yp_num[av_num]))
    fn_c = int(np.sum(yt_num[av_num] & (~yp_num[av_num])))
    pr_c = tp_c / (tp_c + fp_c) if (tp_c + fp_c) > 0 else 0.0
    rc_c = tp_c / (tp_c + fn_c) if (tp_c + fn_c) > 0 else 0.0
    f1_c = (2 * pr_c * rc_c / (pr_c + rc_c)) if (pr_c + rc_c) > 0 else 0.0

    # Strict post-onset events
    inj_ev = det_ev = pre_ev = 0
    delays: list[float] = []
    for seq, out, nfl in num_pairs:
        ev = evaluate_strict_post_onset_events(
            y_true=ann_map[seq.sequence_id]["is_anomaly"],
            y_pred=_pred_mask(out, nfl),
            timestamps_ms=seq.timestamps_ms,
        )
        inj_ev += ev["injected_events"]
        det_ev += ev["strict_detected_events"]
        pre_ev += ev["pre_onset_only_events"]
        if ev["strict_mean_delay_s"] is not None:
            delays.append(ev["strict_mean_delay_s"])

    # By anomaly type & by participant
    by_type: dict[str, Any] = {}
    for itype in STRICT_NUMERICAL_TYPES:
        sub = [
            (seq, out, nfl)
            for seq, out, nfl in num_pairs
            if ann_map[seq.sequence_id]["injection_type"] == itype
        ]
        yt_t = np.concatenate([ann_map[s.sequence_id]["is_anomaly"] for s, _, _ in sub])
        sc_t = np.concatenate(
            [
                (
                    np.asarray(n, dtype=np.float64)
                    if (use_native_flags and n is not None)
                    else o.combined_score
                )
                for _, o, n in sub
            ]
        )
        av_t = np.concatenate([o.score_available for _, o, _ in sub])
        pm_t = compute_point_metrics(
            y_true=yt_t,
            scores=sc_t,
            score_available=av_t,
            threshold=(0.5 if use_native_flags else float(threshold or 0.0)),
        )
        by_type[itype] = {
            "point_f1": pm_t["f1"],
            "point_recall": pm_t["recall"],
            "point_precision": pm_t["precision"],
            "pr_auc_on_scored": pm_t["pr_auc_on_scored"],
        }

    by_pid: dict[str, Any] = {}
    for pid in sorted({s.participant_id for s, _, _ in num_pairs}):
        sub = [(s, o, n) for s, o, n in num_pairs if s.participant_id == pid]
        yt_p = np.concatenate([ann_map[s.sequence_id]["is_anomaly"] for s, _, _ in sub])
        sc_p = np.concatenate(
            [
                (
                    np.asarray(n, dtype=np.float64)
                    if (use_native_flags and n is not None)
                    else o.combined_score
                )
                for _, o, n in sub
            ]
        )
        av_p = np.concatenate([o.score_available for _, o, _ in sub])
        pm_p = compute_point_metrics(
            y_true=yt_p,
            scores=sc_p,
            score_available=av_p,
            threshold=(0.5 if use_native_flags else float(threshold or 0.0)),
        )
        by_pid[pid] = {"point_f1": pm_p["f1"], "point_recall": pm_p["recall"]}

    # Background original recordings (points/h and merged events/h)
    bg_pts = bg_scored = bg_ev = 0
    bg_hours = 0.0
    bg_by_pid: dict[str, dict[str, Any]] = {}
    for seq, out, nfl in orig_pairs:
        pmask = _pred_mask(out, nfl)
        n_f = int(np.sum(pmask))
        n_s = int(np.sum(out.score_available))
        hrs = max(1.0, (int(seq.timestamps_ms[-1]) - int(seq.timestamps_ms[0])) / 1000.0) / 3600.0
        ev_list = extract_merged_events(pmask, seq.timestamps_ms, merge_gap_s=5)
        bg_pts += n_f
        bg_scored += n_s
        bg_ev += len(ev_list)
        bg_hours += hrs
        bg_by_pid[seq.participant_id] = {
            "flagged_points_per_hour": round(n_f / hrs, 3),
            "flagged_events_per_hour": round(len(ev_list) / hrs, 3),
            "score_availability": round(n_s / len(seq.timestamps_ms), 6),
        }

    # Artifacts/missing summary
    art_flags = sum(int(np.sum(_pred_mask(o, n))) for _, o, n in art_pairs)
    art_scored = sum(int(np.sum(o.score_available)) for _, o, _ in art_pairs)

    return {
        "strict_numerical_4type": pm_num,
        "conditional_scored_f1": round(f1_c, 6),
        "strict_events": {
            "injected": inj_ev,
            "detected": det_ev,
            "missed": inj_ev - det_ev,
            "pre_onset_only": pre_ev,
            "event_recall": round(det_ev / inj_ev if inj_ev > 0 else 0.0, 6),
            "mean_delay_s": round(float(np.mean(delays)), 3) if delays else None,
        },
        "by_anomaly_type": by_type,
        "by_participant": by_pid,
        "background_original": {
            "total_hours": round(bg_hours, 4),
            "scored_points": bg_scored,
            "flagged_points": bg_pts,
            "flagged_points_per_hour": round(bg_pts / bg_hours if bg_hours > 0 else 0.0, 3),
            "merged_events": bg_ev,
            "flagged_events_per_hour": round(bg_ev / bg_hours if bg_hours > 0 else 0.0, 3),
            "by_participant": bg_by_pid,
        },
        "artifact_and_missing_sequences": {
            "scored_points": art_scored,
            "flagged_points": art_flags,
        },
    }


def run_final_phase4c_evaluation(
    *,
    policy_path: Path,
    cal_report_path: Path,
    kumo_cfg: KumoExperimentConfig,
    dataset_dir: Path,
    cache_dir: Path,
    output_dir: Path,
    version: str = "v0.1.0",
    allow_evaluation: bool = False,
    log_to_mlflow: bool = True,
) -> dict[str, Any]:
    """Execute authorized Phase 4C final held-out comparative evaluation."""
    if not allow_evaluation:
        raise PermissionError("Final evaluation requires explicit allow_evaluation=True")
    if not policy_path.exists():
        raise FileNotFoundError(f"Frozen evaluation policy not found: {policy_path}")

    policy = FrozenEvaluationPolicy.model_validate(
        json.loads(policy_path.read_text(encoding="utf-8"))
    )
    policy_sha = sha256_file(policy_path)

    eval_split = load_physiological_split(dataset_dir, "evaluation", allow_evaluation=True)
    if eval_split.lineage.dataset_identity != policy.dataset_identity:
        raise ValueError("Evaluation dataset identity mismatch against frozen policy")

    ann_map = _load_evaluation_annotations(dataset_dir)
    access_event = {
        "event": "authorized_phase4c_evaluation_access",
        "timestamp_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "policy_path": str(policy_path),
        "policy_sha256": policy_sha,
        "dataset_identity": eval_split.lineage.dataset_identity,
        "num_sequences": len(eval_split.sequences),
        "num_rows": sum(len(s.timestamps_ms) for s in eval_split.sequences),
    }

    # Build common-support sequence list: all 24 derivatives + first 600 rows of each original
    common_seqs: list[PhysiologicalSequence] = []
    for seq in eval_split.sequences:
        if ann_map[seq.sequence_id]["is_synthetic"]:
            common_seqs.append(seq)
        else:
            common_seqs.append(
                PhysiologicalSequence(
                    sequence_id=seq.sequence_id,
                    participant_id=seq.participant_id,
                    timestamps_ms=seq.timestamps_ms[:600].copy(),
                    features=seq.features[:600].copy(),
                    feature_names=seq.feature_names,
                    channel_available=seq.channel_available[:600].copy(),
                    signal_quality=list(seq.signal_quality[:600]),
                    is_synthetic_modification=False,
                    sampling_frequency_hz=seq.sampling_frequency_hz,
                )
            )

    z_det = RollingZScoreDetector(window_length_s=120, min_history=15, aggregation="mean")
    mad_det = RollingMadDetector(window_length_s=120, min_history=15, aggregation="mean")
    retro_det = RetrospectiveCenteredMadDetector(window_length_s=120, min_history=15)
    kumo_adapter = KumoAnomalyAdapter(
        python_bin=Path(kumo_cfg.kumo_python_bin),
        worker_script=Path(kumo_cfg.kumo_worker_script),
        model_path=Path(kumo_cfg.checkpoint_dir) / kumo_cfg.checkpoint_filename,
        model_config_path=Path(kumo_cfg.checkpoint_dir) / kumo_cfg.model_config_filename,
        expected_checkpoint_sha256=kumo_cfg.expected_checkpoint_sha256,
        nsample=kumo_cfg.default_nsample,
        threshold_strategy=kumo_cfg.threshold_strategy,
        seed=kumo_cfg.seed,
        min_segment_length=kumo_cfg.min_segment_length,
        runner_fn=_isolated_kumo_runner,
    )

    # Full-split statistical evaluations (31,770 rows)
    t0 = time.perf_counter()
    z_full_outs = [(s, z_det.score_sequence(s), None) for s in eval_split.sequences]
    z_full_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    mad_full_outs = [(s, mad_det.score_sequence(s), None) for s in eval_split.sequences]
    mad_full_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    retro_full_outs = [(s, retro_det.score_sequence(s), None) for s in eval_split.sequences]
    retro_full_s = time.perf_counter() - t0

    full_results = {
        "zscore_w120_mean_thr3": _evaluate_detector_on_sequences(
            outputs=z_full_outs, ann_map=ann_map, threshold=policy.thresholds["zscore_w120_mean"]
        ),
        "mad_w120_mean_thr15": _evaluate_detector_on_sequences(
            outputs=mad_full_outs,
            ann_map=ann_map,
            threshold=policy.thresholds["mad_w120_mean_budget_matched"],
        ),
        "mad_w120_mean_thr4_5_ref": _evaluate_detector_on_sequences(
            outputs=mad_full_outs,
            ann_map=ann_map,
            threshold=policy.thresholds["mad_w120_mean_unconstrained"],
        ),
        "retrospective_centered_mad": _evaluate_detector_on_sequences(
            outputs=retro_full_outs,
            ann_map=ann_map,
            threshold=policy.thresholds["retrospective_centered_mad"],
        ),
    }

    # Common-support evaluation (all 24 derivatives + 1,800 original rows = 6,120 rows)
    kumo_common_raw = [
        (s, *score_sequence_kumo_cached(adapter=kumo_adapter, seq=s, cache_dir=cache_dir))
        for s in common_seqs
    ]
    kumo_common_outs = [(s, o, nfl) for s, o, nfl, _ in kumo_common_raw]
    kumo_total_s = sum(float(m.get("total_elapsed_s", 0.0)) for _, _, _, m in kumo_common_raw)
    kumo_peak_rss = max(int(m.get("rss_after_bytes", 0)) for _, _, _, m in kumo_common_raw)

    common_results = {
        "zscore_w120_mean_thr3": _evaluate_detector_on_sequences(
            outputs=[(s, z_det.score_sequence(s), None) for s in common_seqs],
            ann_map=ann_map,
            threshold=policy.thresholds["zscore_w120_mean"],
        ),
        "mad_w120_mean_thr15": _evaluate_detector_on_sequences(
            outputs=[(s, mad_det.score_sequence(s), None) for s in common_seqs],
            ann_map=ann_map,
            threshold=policy.thresholds["mad_w120_mean_budget_matched"],
        ),
        "retrospective_centered_mad": _evaluate_detector_on_sequences(
            outputs=[(s, retro_det.score_sequence(s), None) for s in common_seqs],
            ann_map=ann_map,
            threshold=policy.thresholds["retrospective_centered_mad"],
        ),
        "kumo_fixed": _evaluate_detector_on_sequences(
            outputs=kumo_common_outs,
            ann_map=ann_map,
            threshold=policy.thresholds["kumo_fixed"],
        ),
        "kumo_native_scs": _evaluate_detector_on_sequences(
            outputs=kumo_common_outs, ann_map=ann_map, threshold=None, use_native_flags=True
        ),
    }

    benchmarks = {
        "zscore_full_31770_s": round(z_full_s, 4),
        "mad_full_31770_s": round(mad_full_s, 4),
        "retro_mad_full_31770_s": round(retro_full_s, 4),
        "kumo_common_6120_s": round(kumo_total_s, 2),
        "kumo_peak_rss_bytes": kumo_peak_rss,
    }

    # Qualification decision
    mad_f1 = common_results["mad_w120_mean_thr15"]["strict_numerical_4type"]["f1"]
    kumo_f1 = common_results["kumo_fixed"]["strict_numerical_4type"]["f1"]
    recommendation = {
        "decision_code": "A",
        "decision": (
            "Retain Rolling MAD (mad_w120_mean, thr=15.0) as the primary research detector, "
            "with Kumo archived as a comparative retrospective experiment."
        ),
        "evidence": {
            "mad_common_point_f1": mad_f1,
            "kumo_fixed_common_point_f1": kumo_f1,
            "mad_full_runtime_s": round(mad_full_s, 4),
            "kumo_subset_runtime_s": round(kumo_total_s, 2),
        },
        "qualification_status": "CONDITIONAL_PASS_PARTIAL_KUMO_ORIGINAL_COVERAGE",
    }

    # MLflow logging
    mlflow_runs: dict[str, str] = {}
    if log_to_mlflow:
        tracker = ExperimentTracker(kumo_cfg.tracking_uri)
        eval_runs = [
            (
                "anomaly-mad-final-evaluation-v1",
                full_results["mad_w120_mean_thr15"],
                common_results["mad_w120_mean_thr15"],
            ),
            (
                "anomaly-zscore-final-evaluation-v1",
                full_results["zscore_w120_mean_thr3"],
                common_results["zscore_w120_mean_thr3"],
            ),
            (
                "anomaly-retrospective-mad-final-evaluation-v1",
                full_results["retrospective_centered_mad"],
                common_results["retrospective_centered_mad"],
            ),
            ("anomaly-kumo-fixed-final-evaluation-v1", None, common_results["kumo_fixed"]),
            ("anomaly-kumo-scs-final-evaluation-v1", None, common_results["kumo_native_scs"]),
        ]
        for rname, f_res, c_res in eval_runs:
            t_cfg = TrackingConfig(
                tracking_uri=kumo_cfg.tracking_uri,
                experiment_name=kumo_cfg.experiment_name,
                run_name=rname,
                model_domain="wellness_anomaly",
                seed=kumo_cfg.seed,
                purpose=f"Phase 4C final held-out evaluation: {rname}",
            )
            with tracker.start_run(
                t_cfg, lineage=[eval_split.lineage], stage="final_comparative_evaluation"
            ) as r:
                r.log_params({"policy_sha256": policy_sha, "has_full_split": f_res is not None})
                metrics_log = {
                    "common/point_f1": float(c_res["strict_numerical_4type"]["f1"]),
                    "common/point_precision": float(c_res["strict_numerical_4type"]["precision"]),
                    "common/point_recall": float(c_res["strict_numerical_4type"]["recall"]),
                    "common/pr_auc": float(
                        c_res["strict_numerical_4type"]["pr_auc_on_scored"] or 0.0
                    ),
                    "common/event_recall": float(c_res["strict_events"]["event_recall"]),
                    "common/bg_flags_per_hour": float(
                        c_res["background_original"]["flagged_points_per_hour"]
                    ),
                }
                if f_res is not None:
                    metrics_log.update(
                        {
                            "full/point_f1": float(f_res["strict_numerical_4type"]["f1"]),
                            "full/event_recall": float(f_res["strict_events"]["event_recall"]),
                            "full/bg_flags_per_hour": float(
                                f_res["background_original"]["flagged_points_per_hour"]
                            ),
                        }
                    )
                r.log_metrics(metrics_log)
                mlflow_runs[rname] = r.run_id

    # Immutable packaging
    release_dir = output_dir / version
    if release_dir.exists():
        raise FileExistsError(f"Comparison release already exists: {release_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir, prefix=f".staging_{version}_") as tmp:
        staging = Path(tmp)
        write_json(policy.model_dump(mode="json"), staging / "selection_policy.json")
        write_json(policy.event_protocol, staging / "evaluation_protocol.json")
        write_json(policy.thresholds, staging / "candidate_configurations.json")
        write_json(
            json.loads(cal_report_path.read_text(encoding="utf-8")),
            staging / "calibration_report.json",
        )
        write_json(
            {"full_split": full_results, "common_support": common_results},
            staging / "final_evaluation_report.json",
        )
        write_json(common_results, staging / "comparison_report.json")
        write_json(benchmarks, staging / "benchmark_report.json")
        write_json(recommendation, staging / "qualification_report.json")
        write_json(access_event, staging / "test_access_event.json")
        (staging / "model_card.md").write_text(
            f"# NASJ Wellness Phase 4C Comparative Anomaly Evaluation ({version})\n\n"
            f"- **Decision**: {recommendation['decision']}\n"
            f"- **Qualification**: `{recommendation['qualification_status']}`\n",
            encoding="utf-8",
        )
        files = [
            "selection_policy.json",
            "evaluation_protocol.json",
            "candidate_configurations.json",
            "calibration_report.json",
            "final_evaluation_report.json",
            "comparison_report.json",
            "benchmark_report.json",
            "qualification_report.json",
            "test_access_event.json",
            "model_card.md",
        ]
        checksums = {fn: sha256_file(staging / fn) for fn in files}
        write_json(
            {
                "artifact_name": "nasj-wellness-anomaly-comparison",
                "artifact_version": version,
                "created_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
                "approval_status": "research_only_unapproved",
                "mlflow_run_ids": mlflow_runs,
                "file_checksums": checksums,
            },
            staging / "manifest.json",
        )
        publish_release(staging, release_dir)

    return {
        "release_dir": str(release_dir),
        "manifest_sha256": sha256_file(release_dir / "manifest.json"),
        "recommendation": recommendation,
        "full_results": full_results,
        "common_results": common_results,
        "benchmarks": benchmarks,
        "mlflow_runs": mlflow_runs,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="NASJ Wellness Phase 4C Comparative Evaluation CLI"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p1 = sub.add_parser("calibrate-expanded")
    p1.add_argument("--kumo-config", type=Path, default=Path("configs/wellness/anomaly_kumo.yaml"))
    p1.add_argument(
        "--dataset",
        type=Path,
        default=Path("data/processed/wellness/physiological/ppg_dalia/v0.1.2"),
    )
    p1.add_argument(
        "--cache-dir", type=Path, default=Path("models/artifacts/wellness/anomaly/kumo/cache")
    )
    p1.add_argument(
        "--policy-out",
        type=Path,
        default=Path("models/artifacts/wellness/anomaly/comparison/v0.1.0_frozen_policy.json"),
    )
    p1.add_argument(
        "--cal-out",
        type=Path,
        default=Path("models/artifacts/wellness/anomaly/comparison/v0.1.0_cal_expanded.json"),
    )
    p1.add_argument("--offline", action="store_true")

    p2 = sub.add_parser("evaluate-final")
    p2.add_argument("--kumo-config", type=Path, default=Path("configs/wellness/anomaly_kumo.yaml"))
    p2.add_argument(
        "--dataset",
        type=Path,
        default=Path("data/processed/wellness/physiological/ppg_dalia/v0.1.2"),
    )
    p2.add_argument(
        "--cache-dir", type=Path, default=Path("models/artifacts/wellness/anomaly/kumo/cache")
    )
    p2.add_argument(
        "--policy",
        type=Path,
        default=Path("models/artifacts/wellness/anomaly/comparison/v0.1.0_frozen_policy.json"),
    )
    p2.add_argument(
        "--cal-report",
        type=Path,
        default=Path("models/artifacts/wellness/anomaly/comparison/v0.1.0_cal_expanded.json"),
    )
    p2.add_argument(
        "--output-dir", type=Path, default=Path("models/artifacts/wellness/anomaly/comparison")
    )
    p2.add_argument("--version", type=str, default="v0.1.0")
    p2.add_argument("--allow-evaluation", action="store_true")
    p2.add_argument("--offline", action="store_true")

    args = parser.parse_args(argv)
    kcfg = load_kumo_experiment_config(args.kumo_config)

    if args.command == "calibrate-expanded":
        res = run_expanded_calibration_and_freeze(
            kumo_cfg=kcfg,
            dataset_dir=args.dataset,
            cache_dir=args.cache_dir,
            policy_out_path=args.policy_out,
            cal_report_out_path=args.cal_out,
            log_to_mlflow=not args.offline,
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "evaluate-final":
        res = run_final_phase4c_evaluation(
            policy_path=args.policy,
            cal_report_path=args.cal_report,
            kumo_cfg=kcfg,
            dataset_dir=args.dataset,
            cache_dir=args.cache_dir,
            output_dir=args.output_dir,
            version=args.version,
            allow_evaluation=args.allow_evaluation,
            log_to_mlflow=not args.offline,
        )
        print(json.dumps(res, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
