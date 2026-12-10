"""Phase 4B NVIDIA Kumo-Anomaly integration, calibration, benchmarking, and packaging CLI."""

from __future__ import annotations

import argparse
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from pydantic import Field

from nasj_ai.mlops.config import TrackingConfig
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.schemas.common import StrictModel
from nasj_ai.wellness.anomaly.calibration import (
    NUMERICAL_ANOMALY_TYPES,
    ControlledAnomalyScenario,
    generate_calibration_scenarios,
    select_calibrated_threshold,
)
from nasj_ai.wellness.anomaly.data import (
    APPROVED_FEATURE_COLUMNS,
    PhysiologicalSequence,
    load_physiological_split,
)
from nasj_ai.wellness.anomaly.evaluation import (
    compute_point_metrics,
    evaluate_detector_on_calibration,
)
from nasj_ai.wellness.anomaly.events import evaluate_events, extract_merged_events
from nasj_ai.wellness.anomaly.kumo_adapter import KumoAnomalyAdapter
from nasj_ai.wellness.anomaly.statistical import RollingMadDetector, RollingZScoreDetector
from nasj_ai.wellness.datasets.storage import publish_release, sha256_file, write_json


class KumoExperimentConfig(StrictModel):
    """Typed configuration for Phase 4B Kumo-Anomaly experiments."""

    experiment_name: str = Field(default="nasj/wellness/anomaly-detection", min_length=1)
    tracking_uri: str = Field(default="http://127.0.0.1:5000", min_length=5)
    seed: int = Field(default=42, ge=0)
    sensitivity_seeds: list[int] = Field(default_factory=lambda: [7, 123])
    kumo_python_bin: str
    kumo_worker_script: str
    checkpoint_dir: str
    checkpoint_filename: str = "final_model.pth"
    model_config_filename: str = "curriculum_medium.yaml"
    expected_checkpoint_sha256: str
    sdk_commit: str
    hf_revision: str
    default_nsample: int = Field(default=5, ge=1, le=50)
    comparison_nsample: int = Field(default=10, ge=1, le=50)
    threshold_strategy: str = "scs"
    min_segment_length: int = Field(default=100, ge=10)
    max_background_flags_per_hour: float = Field(default=60.0, gt=0.0)
    dev_subset_rows_per_participant: int = Field(default=300, ge=100)
    artifact_output_dir: str = "models/artifacts/wellness/anomaly/kumo"
    artifact_version: str = "v0.1.0"


def load_kumo_experiment_config(path: Path) -> KumoExperimentConfig:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return KumoExperimentConfig.model_validate(raw)


def _slice_seq(seq: PhysiologicalSequence, n_rows: int, suffix: str) -> PhysiologicalSequence:
    return PhysiologicalSequence(
        sequence_id=f"{seq.sequence_id}_{suffix}",
        participant_id=seq.participant_id,
        timestamps_ms=seq.timestamps_ms[:n_rows].copy(),
        features=seq.features[:n_rows].copy(),
        feature_names=seq.feature_names,
        channel_available=seq.channel_available[:n_rows].copy(),
        signal_quality=list(seq.signal_quality[:n_rows]),
        is_synthetic_modification=seq.is_synthetic_modification,
        sampling_frequency_hz=seq.sampling_frequency_hz,
    )


def evaluate_strict_post_onset_events(
    *,
    y_true: np.ndarray,
    y_pred: np.ndarray,
    timestamps_ms: np.ndarray,
    merge_gap_s: int = 5,
    post_onset_tol_s: int = 10,
) -> dict[str, Any]:
    """Strict event matcher: pre-onset flags cannot count as post-onset detections."""
    gt_events = extract_merged_events(y_true, timestamps_ms, merge_gap_s=merge_gap_s)
    pred_events = extract_merged_events(y_pred, timestamps_ms, merge_gap_s=merge_gap_s)
    tol_ms = post_onset_tol_s * 1000
    matched_gt = 0
    pre_onset_only = 0
    delays_s: list[float] = []
    for ge in gt_events:
        post_hits = [
            pe
            for pe in pred_events
            if pe.end_ms >= ge.start_ms and pe.start_ms <= ge.end_ms + tol_ms
        ]
        if post_hits:
            matched_gt += 1
            delays_s.append(max(0.0, (post_hits[0].start_ms - ge.start_ms) / 1000.0))
        else:
            pre_hits = [
                pe
                for pe in pred_events
                if pe.end_ms >= ge.start_ms - tol_ms and pe.end_ms < ge.start_ms
            ]
            if pre_hits:
                pre_onset_only += 1
    return {
        "injected_events": len(gt_events),
        "strict_detected_events": matched_gt,
        "pre_onset_only_events": pre_onset_only,
        "strict_event_recall": round(matched_gt / len(gt_events) if gt_events else 0.0, 6),
        "strict_mean_delay_s": round(float(np.mean(delays_s)), 3) if delays_s else None,
    }


def run_kumo_phase4b(
    *,
    cfg: KumoExperimentConfig,
    dataset_dir: Path,
    log_to_mlflow: bool = True,
) -> dict[str, Any]:
    """Execute real Kumo-Anomaly inference, calibration, comparison, and packaging."""
    ckp_dir = Path(cfg.checkpoint_dir)
    model_path = ckp_dir / cfg.checkpoint_filename
    model_cfg_path = ckp_dir / cfg.model_config_filename

    ref_split = load_physiological_split(dataset_dir, "reference", allow_evaluation=False)
    cal_split = load_physiological_split(dataset_dir, "calibration", allow_evaluation=False)
    scenarios = generate_calibration_scenarios(cal_split, seed=cfg.seed)

    adapter = KumoAnomalyAdapter(
        python_bin=Path(cfg.kumo_python_bin),
        worker_script=Path(cfg.kumo_worker_script),
        model_path=model_path,
        model_config_path=model_cfg_path,
        expected_checkpoint_sha256=cfg.expected_checkpoint_sha256,
        nsample=cfg.default_nsample,
        threshold_strategy=cfg.threshold_strategy,
        seed=cfg.seed,
        min_segment_length=cfg.min_segment_length,
    )

    # 1. Smoke + empirical causality test on deterministic 300-row synthetic sequence
    rng = np.random.default_rng(cfg.seed)
    n_sm = 300
    sm_feats = np.column_stack(
        [0.05 + 0.01 * rng.normal(size=n_sm), 2.0 + 0.05 * rng.normal(size=n_sm)]
    )
    sm_feats[150:166, 1] += 6.0
    sm_seq = PhysiologicalSequence(
        sequence_id="kumo_smoke",
        participant_id="synthetic",
        timestamps_ms=np.arange(n_sm, dtype=np.int64) * 1000,
        features=sm_feats,
        feature_names=APPROVED_FEATURE_COLUMNS,
        channel_available=np.ones((n_sm, 2), dtype=bool),
        signal_quality=["valid"] * n_sm,
        is_synthetic_modification=True,
        sampling_frequency_hz=1.0,
    )
    sm_out = adapter.score_sequence(sm_seq)
    sm_meta = dict(adapter.last_run_meta)

    sm_feats_fut = sm_feats.copy()
    sm_feats_fut[200:, 1] += 50.0
    sm_seq_fut = PhysiologicalSequence(
        sequence_id="kumo_smoke_future_mod",
        participant_id="synthetic",
        timestamps_ms=sm_seq.timestamps_ms,
        features=sm_feats_fut,
        feature_names=APPROVED_FEATURE_COLUMNS,
        channel_available=sm_seq.channel_available,
        signal_quality=sm_seq.signal_quality,
        is_synthetic_modification=True,
        sampling_frequency_hz=1.0,
    )
    sm_fut_out = adapter.score_sequence(sm_seq_fut)
    past_max_diff = float(
        np.max(np.abs(sm_out.combined_score[:150] - sm_fut_out.combined_score[:150]))
    )
    context_semantics = {
        "execution_mode": "retrospective_batch",
        "empirical_past_mae_max_diff_when_future_modified": round(past_max_diff, 6),
        "uses_future_context": past_max_diff > 1e-6,
        "explanation": (
            "Kumo-Anomaly uses sequence-level scaling and bidirectional diffusion Transformer "
            "attention over 100-step windows; modifying t>=200 changes MAE scores for t<150."
        ),
    }

    # 2. Representative CPU development subset (1 ref, 3 cal orig, S7 scenarios)
    n_sub = cfg.dev_subset_rows_per_participant
    ref_seq_sub = _slice_seq(ref_split.sequences[0], n_sub, f"sub{n_sub}")
    ref_out = adapter.score_sequence(ref_seq_sub)

    cal_orig_subs = [_slice_seq(s, n_sub, f"sub{n_sub}") for s in cal_split.sequences]
    cal_orig_outs = [adapter.score_sequence(s) for s in cal_orig_subs]
    cal_orig_native_flags = [
        adapter.last_native_flags.copy()
        if adapter.last_native_flags is not None
        else np.zeros(len(s.timestamps_ms), dtype=bool)
        for s in cal_orig_subs
    ]
    # Re-score cal_orig_outs cleanly with native flags captured per call:
    cal_orig_outs = []
    cal_orig_native_flags = []
    for s in cal_orig_subs:
        cal_orig_outs.append(adapter.score_sequence(s))
        assert adapter.last_native_flags is not None
        cal_orig_native_flags.append(adapter.last_native_flags.copy())

    # Controlled calibration derivatives for participant ppg_dalia_S7 (all 9 scenario types)
    s7_scenarios: list[ControlledAnomalyScenario] = [
        sc for sc in scenarios if sc.participant_id == "ppg_dalia_S7"
    ]
    s7_num_outs: list[tuple[ControlledAnomalyScenario, Any, np.ndarray]] = []
    s7_qual_outs: list[tuple[ControlledAnomalyScenario, Any]] = []
    s7_unsup_outs: list[tuple[ControlledAnomalyScenario, Any]] = []

    for sc in s7_scenarios:
        out = adapter.score_sequence(sc.sequence)
        assert adapter.last_native_flags is not None
        nfl = adapter.last_native_flags.copy()
        if sc.unsupported_input_only:
            s7_unsup_outs.append((sc, out))
        elif sc.scenario_type in NUMERICAL_ANOMALY_TYPES:
            s7_num_outs.append((sc, out, nfl))
        else:
            s7_qual_outs.append((sc, out))

    # 3. Threshold calibration (SDK native SCS vs NASJ fixed threshold on MAE)
    y_true_s7 = np.concatenate([sc.is_numerical_anomaly for sc, _, _ in s7_num_outs])
    scores_s7 = np.concatenate([o.combined_score for _, o, _ in s7_num_outs])
    avail_s7 = np.concatenate([o.score_available for _, o, _ in s7_num_outs])
    native_s7 = np.concatenate([nfl for _, _, nfl in s7_num_outs])

    # Native SCS metrics
    native_pm = compute_point_metrics(
        y_true=y_true_s7,
        scores=native_s7.astype(np.float64),
        score_available=avail_s7,
        threshold=0.5,
    )
    native_bg_flags = sum(int(np.sum(nfl)) for nfl in cal_orig_native_flags)
    native_bg_hours = sum(
        max(1.0, (int(s.timestamps_ms[-1]) - int(s.timestamps_ms[0])) / 1000.0) / 3600.0
        for s in cal_orig_subs
    )

    # Fixed threshold sweep from empirical calibration MAE quantiles
    bg_maes = np.concatenate([o.combined_score[o.score_available] for o in cal_orig_outs])
    cand_thrs = sorted(
        {round(float(np.percentile(bg_maes, q)), 4) for q in (90.0, 95.0, 97.5, 98.5, 99.0, 99.5)}
    )
    kumo_sweep: list[dict[str, Any]] = []
    for thr in cand_thrs:
        pm = compute_point_metrics(
            y_true=y_true_s7, scores=scores_s7, score_available=avail_s7, threshold=thr
        )
        det_ev = sum(
            evaluate_events(
                y_true=sc.is_numerical_anomaly,
                y_pred=o.score_available & (o.combined_score >= thr),
                timestamps_ms=sc.sequence.timestamps_ms,
            )["detected_events"]
            for sc, o, _ in s7_num_outs
        )
        bg_f = sum(
            int(np.sum(o.score_available & (o.combined_score >= thr))) for o in cal_orig_outs
        )
        bg_sc = sum(int(np.sum(o.score_available)) for o in cal_orig_outs)
        kumo_sweep.append(
            {
                "threshold": thr,
                "point_precision": pm["precision"],
                "point_recall": pm["recall"],
                "point_f1": pm["f1"],
                "point_fpr": pm["fpr"],
                "pr_auc_on_scored": pm["pr_auc_on_scored"],
                "roc_auc_on_scored": pm["roc_auc_on_scored"],
                "score_availability": pm["score_availability"],
                "injected_events": len(s7_num_outs),
                "detected_events": det_ev,
                "event_recall": round(det_ev / len(s7_num_outs), 6),
                "background_flag_rate": round(bg_f / bg_sc if bg_sc > 0 else 0.0, 6),
                "background_flags_per_hour": round(bg_f / native_bg_hours, 3),
            }
        )
    kumo_cal_sel = select_calibrated_threshold(
        sweep_rows=kumo_sweep,
        max_background_flags_per_hour=cfg.max_background_flags_per_hour,
    )
    sel_thr = float(kumo_cal_sel["selected_threshold"])

    # Strict post-onset + 4-type numerical-only (excluding motion_artifact) breakdown
    strict_ev_hits = sum(
        evaluate_strict_post_onset_events(
            y_true=sc.is_numerical_anomaly,
            y_pred=o.score_available & (o.combined_score >= sel_thr),
            timestamps_ms=sc.sequence.timestamps_ms,
        )["strict_detected_events"]
        for sc, o, _ in s7_num_outs
    )
    num_only_4 = [(sc, o) for sc, o, _ in s7_num_outs if sc.scenario_type != "motion_artifact"]
    pm_4type = compute_point_metrics(
        y_true=np.concatenate([sc.is_numerical_anomaly for sc, _ in num_only_4]),
        scores=np.concatenate([o.combined_score for _, o in num_only_4]),
        score_available=np.concatenate([o.score_available for _, o in num_only_4]),
        threshold=sel_thr,
    )

    # 4. Reduced sampling comparison (nsample=10) + seed sensitivity (7, 123) on sudden_change
    sudden_sc = next(sc for sc, _, _ in s7_num_outs if sc.scenario_type == "sudden_change")
    sudden_base_out = next(o for sc, o, _ in s7_num_outs if sc.scenario_type == "sudden_change")

    adapter_ns10 = KumoAnomalyAdapter(
        python_bin=Path(cfg.kumo_python_bin),
        worker_script=Path(cfg.kumo_worker_script),
        model_path=model_path,
        model_config_path=model_cfg_path,
        expected_checkpoint_sha256=cfg.expected_checkpoint_sha256,
        nsample=cfg.comparison_nsample,
        threshold_strategy=cfg.threshold_strategy,
        seed=cfg.seed,
        min_segment_length=cfg.min_segment_length,
    )
    out_ns10 = adapter_ns10.score_sequence(sudden_sc.sequence)
    ns10_meta = dict(adapter_ns10.last_run_meta)

    seed_results: dict[str, Any] = {}
    for s_val in [cfg.seed, *cfg.sensitivity_seeds]:
        ad_s = KumoAnomalyAdapter(
            python_bin=Path(cfg.kumo_python_bin),
            worker_script=Path(cfg.kumo_worker_script),
            model_path=model_path,
            model_config_path=model_cfg_path,
            expected_checkpoint_sha256=cfg.expected_checkpoint_sha256,
            nsample=cfg.default_nsample,
            threshold_strategy=cfg.threshold_strategy,
            seed=s_val,
            min_segment_length=cfg.min_segment_length,
        )
        o_s = ad_s.score_sequence(sudden_sc.sequence)
        pm_s = compute_point_metrics(
            y_true=sudden_sc.is_numerical_anomaly,
            scores=o_s.combined_score,
            score_available=o_s.score_available,
            threshold=sel_thr,
        )
        seed_results[str(s_val)] = {
            "point_f1": pm_s["f1"],
            "mean_mae": round(float(np.mean(o_s.combined_score[o_s.score_available])), 6),
            "elapsed_s": ad_s.last_run_meta.get("total_elapsed_s"),
        }

    # 5. Fair comparison on same S7 subset + full calibration budget-matched MAD
    z_det = RollingZScoreDetector(window_length_s=120, min_history=15, aggregation="mean")
    mad_det = RollingMadDetector(window_length_s=120, min_history=15, aggregation="mean")

    z_s7_pm = compute_point_metrics(
        y_true=y_true_s7,
        scores=np.concatenate(
            [z_det.score_sequence(sc.sequence).combined_score for sc, _, _ in s7_num_outs]
        ),
        score_available=np.concatenate(
            [z_det.score_sequence(sc.sequence).score_available for sc, _, _ in s7_num_outs]
        ),
        threshold=3.0,
    )
    mad_s7_pm = compute_point_metrics(
        y_true=y_true_s7,
        scores=np.concatenate(
            [mad_det.score_sequence(sc.sequence).combined_score for sc, _, _ in s7_num_outs]
        ),
        score_available=np.concatenate(
            [mad_det.score_sequence(sc.sequence).score_available for sc, _, _ in s7_num_outs]
        ),
        threshold=15.0,
    )
    mad_full_eb = evaluate_detector_on_calibration(
        detector=mad_det,
        cal_split=cal_split,
        scenarios=scenarios,
        thresholds=[15.0],
    )
    mad_budget_full = mad_full_eb["sweep_rows"][0]

    # 6. MLflow logging
    mlflow_runs: dict[str, str] = {}
    if log_to_mlflow:
        tracker = ExperimentTracker(cfg.tracking_uri)
        runs_payload: list[tuple[str, dict[str, Any], dict[str, float]]] = [
            (
                "anomaly-kumo-pretrained-smoke-v1",
                {
                    "nsample": cfg.default_nsample,
                    "threshold_strategy": cfg.threshold_strategy,
                    "checkpoint_sha256": adapter.checkpoint_sha256,
                },
                {
                    "smoke/elapsed_s": float(sm_meta.get("total_elapsed_s", 0.0)),
                    "smoke/peak_rss_mb": round(float(sm_meta.get("rss_after_bytes", 0)) / 1e6, 2),
                    "causality/past_max_diff": past_max_diff,
                },
            ),
            (
                "anomaly-kumo-pretrained-default-v1",
                {
                    "nsample": cfg.default_nsample,
                    "threshold_strategy": cfg.threshold_strategy,
                    "execution_mode": "retrospective_batch",
                },
                {
                    "calibration_subset/native_point_f1": float(native_pm["f1"]),
                    "calibration_subset/native_bg_flags_per_hour": round(
                        native_bg_flags / native_bg_hours, 3
                    ),
                    "calibration_subset/pr_auc_on_scored": float(
                        kumo_cal_sel["selected_metrics"]["pr_auc_on_scored"] or 0.0
                    ),
                    "calibration_subset/roc_auc_on_scored": float(
                        kumo_cal_sel["selected_metrics"]["roc_auc_on_scored"] or 0.0
                    ),
                    "reference_subset/mean_mae": round(
                        float(np.mean(ref_out.combined_score[ref_out.score_available])), 6
                    ),
                },
            ),
            (
                "anomaly-kumo-reduced-sampling-v1",
                {"nsample_default": cfg.default_nsample, "nsample_comp": cfg.comparison_nsample},
                {
                    "sudden_change/ns5_elapsed_s": float(
                        seed_results[str(cfg.seed)]["elapsed_s"] or 0.0
                    ),
                    "sudden_change/ns10_elapsed_s": float(ns10_meta.get("total_elapsed_s", 0.0)),
                    "sudden_change/ns5_vs_ns10_mae_diff": round(
                        float(
                            np.max(
                                np.abs(
                                    sudden_base_out.combined_score[sudden_base_out.score_available]
                                    - out_ns10.combined_score[out_ns10.score_available]
                                )
                            )
                        ),
                        6,
                    ),
                },
            ),
            (
                "anomaly-kumo-fixed-threshold-v1",
                {
                    "selected_threshold": sel_thr,
                    "met_background_budget": kumo_cal_sel["met_background_budget"],
                },
                {
                    "calibration_subset/point_f1": float(
                        kumo_cal_sel["selected_metrics"]["point_f1"]
                    ),
                    "calibration_subset/point_precision": float(
                        kumo_cal_sel["selected_metrics"]["point_precision"]
                    ),
                    "calibration_subset/point_recall": float(
                        kumo_cal_sel["selected_metrics"]["point_recall"]
                    ),
                    "calibration_subset/event_recall": float(
                        kumo_cal_sel["selected_metrics"]["event_recall"]
                    ),
                    "calibration_subset/strict_event_recall": round(
                        strict_ev_hits / len(s7_num_outs), 6
                    ),
                    "calibration_subset/bg_flags_per_hour": float(
                        kumo_cal_sel["selected_metrics"]["background_flags_per_hour"]
                    ),
                    "calibration_subset/4type_numerical_f1": float(pm_4type["f1"]),
                },
            ),
            (
                "anomaly-mad-budget-matched-v1",
                {"detector": "mad_w120_mean", "threshold": 15.0},
                {
                    "calibration_full/point_f1": float(mad_budget_full["point_f1"]),
                    "calibration_full/event_recall": float(mad_budget_full["event_recall"]),
                    "calibration_full/bg_flags_per_hour": float(
                        mad_budget_full["background_flags_per_hour"]
                    ),
                    "calibration_subset_s7/point_f1": float(mad_s7_pm["f1"]),
                },
            ),
        ]
        for rname, rparams, rmetrics in runs_payload:
            t_cfg = TrackingConfig(
                tracking_uri=cfg.tracking_uri,
                experiment_name=cfg.experiment_name,
                run_name=rname,
                model_domain="wellness_anomaly",
                seed=cfg.seed,
                purpose=f"Phase 4B Kumo integration run: {rname}",
            )
            with tracker.start_run(
                t_cfg, lineage=[cal_split.lineage], stage="kumo_integration"
            ) as r:
                r.log_params(rparams)
                r.log_metrics(rmetrics)
                mlflow_runs[rname] = r.run_id

    # 7. Package immutable release models/artifacts/wellness/anomaly/kumo/v0.1.0/
    out_dir = Path(cfg.artifact_output_dir)
    release_dir = out_dir / cfg.artifact_version
    if release_dir.exists():
        raise FileExistsError(f"Kumo release already exists: {release_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        dir=out_dir, prefix=f".staging_{cfg.artifact_version}_"
    ) as tmp:
        staging = Path(tmp)
        write_json(
            json.loads((ckp_dir / "source_manifest.json").read_text(encoding="utf-8")),
            staging / "checkpoint_reference.json",
        )
        write_json(
            {
                "sdk_repo": "https://github.com/NVIDIA/Kumo-TS",
                "sdk_commit": cfg.sdk_commit,
                "package": "kumo-anomaly==1.0.1",
                "torch_version": sm_meta.get("torch_version"),
                "cuda_available": sm_meta.get("cuda_available"),
                "num_threads": sm_meta.get("num_threads"),
            },
            staging / "sdk_environment.json",
        )
        write_json(cfg.model_dump(mode="json"), staging / "inference_config.json")
        write_json(
            {
                "approved_features": list(APPROVED_FEATURE_COLUMNS),
                "units": {"motion_energy": "g_rms_deviation", "eda_us": "uS"},
                "sampling_frequency_hz": 1.0,
            },
            staging / "feature_schema.json",
        )
        write_json(context_semantics, staging / "context_semantics.json")
        write_json(
            {
                "missing_data_handling": "split_at_invalid_intervals_no_nan_forwarding",
                "min_segment_length": cfg.min_segment_length,
            },
            staging / "quality_policy.json",
        )
        write_json(
            {
                "native_scs": native_pm,
                "native_bg_flags_per_hour": round(native_bg_flags / native_bg_hours, 3),
                "nasj_fixed_threshold": kumo_cal_sel,
                "sweep": kumo_sweep,
            },
            staging / "threshold_config.json",
        )
        write_json(
            {
                "subset_note": (
                    f"CPU development subset ({n_sub} rows/participant: 1 ref, 3 cal orig, "
                    f"9 S7 scenarios) due to ~0.33s/obs CPU diffusion runtime."
                ),
                "kumo_selected": kumo_cal_sel["selected_metrics"],
                "kumo_4type_numerical_only": pm_4type,
                "strict_post_onset_events": {
                    "injected": len(s7_num_outs),
                    "strict_detected": strict_ev_hits,
                    "strict_recall": round(strict_ev_hits / len(s7_num_outs), 6),
                },
                "quality_artifact_isolation": {
                    "artifact_points": sum(
                        int(np.sum(sc.is_quality_artifact)) for sc, _ in s7_qual_outs
                    ),
                    "scored_points": sum(
                        int(np.sum(sc.is_quality_artifact & o.score_available))
                        for sc, o in s7_qual_outs
                    ),
                },
                "unsupported_hr_only": {
                    "scored_points": sum(int(np.sum(o.score_available)) for _, o in s7_unsup_outs),
                    "flagged_points": sum(
                        int(np.sum(o.score_available & (o.combined_score >= sel_thr)))
                        for _, o in s7_unsup_outs
                    ),
                },
                "seed_sensitivity_sudden_change": seed_results,
            },
            staging / "calibration_report.json",
        )
        write_json(
            {
                "s7_subset_comparison": {
                    "kumo_fixed": kumo_cal_sel["selected_metrics"],
                    "zscore_w120_mean_thr3": z_s7_pm,
                    "mad_w120_mean_thr15": mad_s7_pm,
                },
                "full_calibration_mad_budget_matched": mad_budget_full,
            },
            staging / "comparison_report.json",
        )
        write_json(
            {
                "smoke_300_rows_meta": sm_meta,
                "nsample_10_meta": ns10_meta,
                "seed_runtimes": seed_results,
            },
            staging / "benchmark_report.json",
        )
        write_json(
            {
                "evaluation_split_accessed": False,
                "execution_mode": "retrospective_batch",
                "max_background_flags_per_hour": cfg.max_background_flags_per_hour,
            },
            staging / "evaluation_protocol.json",
        )
        (staging / "model_card.md").write_text(
            f"# NASJ Research Integration — NVIDIA Kumo-Anomaly ({cfg.artifact_version})\n\n"
            f"- **Pretrained Checkpoint**: `nvidia/Kumo-Anomaly` (`{cfg.hf_revision}`)\n"
            f"- **Execution Mode**: `retrospective_batch` (uses future context)\n"
            "- **Approval Status**: `research_only_unapproved`\n"
            "- **Note**: Evaluated on a documented CPU development subset of `ppg_dalia/v0.1.2`.\n",
            encoding="utf-8",
        )

        files = [
            "checkpoint_reference.json",
            "sdk_environment.json",
            "inference_config.json",
            "feature_schema.json",
            "context_semantics.json",
            "quality_policy.json",
            "threshold_config.json",
            "calibration_report.json",
            "comparison_report.json",
            "benchmark_report.json",
            "evaluation_protocol.json",
            "model_card.md",
        ]
        checksums = {fn: sha256_file(staging / fn) for fn in files}
        write_json(
            {
                "artifact_name": "nasj-wellness-kumo-anomaly-research",
                "artifact_version": cfg.artifact_version,
                "created_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
                "approval_status": "research_only_unapproved",
                "dataset_lineage": cal_split.lineage.model_dump(mode="json"),
                "mlflow_run_ids": mlflow_runs,
                "file_checksums": checksums,
            },
            staging / "manifest.json",
        )
        publish_release(staging, release_dir)

    return {
        "release_dir": str(release_dir),
        "manifest_sha256": sha256_file(release_dir / "manifest.json"),
        "context_semantics": context_semantics,
        "kumo_selected_threshold": kumo_cal_sel,
        "native_scs": native_pm,
        "zscore_s7": z_s7_pm,
        "mad_s7": mad_s7_pm,
        "mad_budget_full": mad_budget_full,
        "seed_sensitivity": seed_results,
        "mlflow_runs": mlflow_runs,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NASJ Wellness Phase 4B Kumo CLI")
    parser.add_argument("--config", type=Path, default=Path("configs/wellness/anomaly_kumo.yaml"))
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path("data/processed/wellness/physiological/ppg_dalia/v0.1.2"),
    )
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args(argv)
    cfg = load_kumo_experiment_config(args.config)
    res = run_kumo_phase4b(cfg=cfg, dataset_dir=args.dataset, log_to_mlflow=not args.offline)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
