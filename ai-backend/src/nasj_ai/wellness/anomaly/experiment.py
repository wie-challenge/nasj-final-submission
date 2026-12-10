"""Reproducible CLI for Phase 4A statistical anomaly detection experiments."""

from __future__ import annotations

import argparse
import json
import time
import tracemalloc
from pathlib import Path
from typing import Any

import numpy as np

from nasj_ai.mlops.config import TrackingConfig
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.wellness.anomaly.artifacts import package_statistical_baseline
from nasj_ai.wellness.anomaly.calibration import (
    generate_calibration_scenarios,
    select_calibrated_threshold,
)
from nasj_ai.wellness.anomaly.config import (
    AnomalyBaselineConfig,
    load_anomaly_baseline_config,
)
from nasj_ai.wellness.anomaly.data import load_physiological_split
from nasj_ai.wellness.anomaly.evaluation import (
    evaluate_detector_on_calibration,
    summarize_at_threshold,
)
from nasj_ai.wellness.anomaly.preprocessing import fit_reference_normalization
from nasj_ai.wellness.anomaly.quality import assess_sequence_quality
from nasj_ai.wellness.anomaly.statistical import (
    AnomalyDetector,
    EwmaResidualDetector,
    MahalanobisBaselineDetector,
    RollingMadDetector,
    RollingZScoreDetector,
)
from nasj_ai.wellness.datasets.storage import sha256_file

FAMILY_RUN_NAMES: dict[str, str] = {
    "rolling_zscore": "anomaly-rolling-zscore-v1",
    "rolling_mad": "anomaly-rolling-mad-v1",
    "ewma_residual": "anomaly-ewma-v1",
    "multivariate_mahalanobis": "anomaly-multivariate-baseline-v1",
}


def _benchmark_detector(
    detector: AnomalyDetector,
    sample_seq: Any,
) -> dict[str, Any]:
    """Measure initialization, batch latency, per-observation latency, and peak Python memory."""
    tracemalloc.start()
    t0 = time.perf_counter()
    out = detector.score_sequence(sample_seq)
    batch_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    n_obs = len(sample_seq.timestamps_ms)
    per_obs_us = (batch_ms * 1000.0) / max(1, n_obs)

    # Repeated short-sequence runs for median/p95 latency
    lat_ms: list[float] = []
    for _ in range(5):
        ts = time.perf_counter()
        _ = detector.score_sequence(sample_seq)
        lat_ms.append((time.perf_counter() - ts) * 1000.0)
    arr = np.asarray(lat_ms, dtype=np.float64)

    return {
        "sequence_length": n_obs,
        "batch_median_ms": round(float(np.median(arr)), 3),
        "batch_p95_ms": round(float(np.percentile(arr, 95)), 3),
        "per_observation_us": round(per_obs_us, 3),
        "peak_traced_bytes": int(peak_bytes),
        "score_availability": round(float(np.mean(out.score_available)), 6),
    }


def run_phase4a_experiments(
    *,
    cfg: AnomalyBaselineConfig,
    dataset_dir: Path,
    tracking_uri: str | None = None,
    log_to_mlflow: bool = True,
) -> dict[str, Any]:
    """Execute bounded Phase 4A reference/calibration experiments (never accesses evaluation)."""
    uri = tracking_uri or cfg.tracking_uri
    ref_split = load_physiological_split(dataset_dir, "reference", allow_evaluation=False)
    cal_split = load_physiological_split(dataset_dir, "calibration", allow_evaluation=False)

    ref_quality = {
        seq.sequence_id: assess_sequence_quality(
            seq, flatline_window_s=cfg.flatline_window_s, flatline_eps=cfg.flatline_eps
        ).state_counts
        for seq in ref_split.sequences
    }
    cal_quality = {
        seq.sequence_id: assess_sequence_quality(
            seq, flatline_window_s=cfg.flatline_window_s, flatline_eps=cfg.flatline_eps
        ).state_counts
        for seq in cal_split.sequences
    }

    norm_params = fit_reference_normalization(
        ref_split,
        flatline_window_s=cfg.flatline_window_s,
        flatline_eps=cfg.flatline_eps,
    )
    scenarios = generate_calibration_scenarios(cal_split, seed=cfg.seed)

    # Bounded candidate grid
    candidates_by_family: dict[str, list[tuple[str, AnomalyDetector, dict[str, Any]]]] = {
        "rolling_zscore": [],
        "rolling_mad": [],
        "ewma_residual": [],
        "multivariate_mahalanobis": [],
    }
    for w in cfg.window_lengths_s:
        for agg in cfg.aggregation_modes:
            candidates_by_family["rolling_zscore"].append(
                (
                    f"zscore_w{w}_{agg}",
                    RollingZScoreDetector(
                        window_length_s=w,
                        min_history=cfg.min_history_samples,
                        aggregation=agg,
                    ),
                    {"window_length_s": w, "aggregation": agg},
                )
            )
            candidates_by_family["rolling_mad"].append(
                (
                    f"mad_w{w}_{agg}",
                    RollingMadDetector(
                        window_length_s=w,
                        min_history=cfg.min_history_samples,
                        aggregation=agg,
                    ),
                    {"window_length_s": w, "aggregation": agg},
                )
            )
    for alpha in cfg.ewma_alphas:
        for agg in cfg.aggregation_modes:
            candidates_by_family["ewma_residual"].append(
                (
                    f"ewma_a{alpha}_{agg}",
                    EwmaResidualDetector(
                        alpha=alpha,
                        min_history=cfg.min_history_samples,
                        aggregation=agg,
                    ),
                    {"alpha": alpha, "aggregation": agg},
                )
            )
    candidates_by_family["multivariate_mahalanobis"].append(
        ("mahalanobis_ref", MahalanobisBaselineDetector(norm_params), {"cov_reg": 1e-3})
    )

    tracker = ExperimentTracker(uri) if log_to_mlflow else None
    family_winners: dict[str, Any] = {}
    all_candidates_summary: list[dict[str, Any]] = []
    mlflow_run_ids: dict[str, str] = {}

    for family, items in candidates_by_family.items():
        best_for_family: dict[str, Any] | None = None
        best_detector: AnomalyDetector | None = None
        best_eval_bundle: dict[str, Any] | None = None

        for cand_label, det, det_params in items:
            eb = evaluate_detector_on_calibration(
                detector=det,
                cal_split=cal_split,
                scenarios=scenarios,
                thresholds=cfg.candidate_thresholds,
                merge_gap_s=cfg.event_merge_gap_s,
                match_tolerance_s=cfg.event_match_tolerance_s,
                min_event_duration_s=cfg.min_event_duration_s,
            )
            cal_sel = select_calibrated_threshold(
                sweep_rows=eb["sweep_rows"],
                max_background_flags_per_hour=cfg.max_background_flags_per_hour,
            )
            sel_m = cal_sel["selected_metrics"]
            row = {
                "family": family,
                "candidate_label": cand_label,
                "params": det_params,
                "selected_threshold": cal_sel["selected_threshold"],
                "met_background_budget": cal_sel["met_background_budget"],
                **sel_m,
            }
            all_candidates_summary.append(row)

            if best_for_family is None or (
                row["met_background_budget"],
                row["point_f1"],
                row["event_recall"],
            ) > (
                best_for_family["met_background_budget"],
                best_for_family["point_f1"],
                best_for_family["event_recall"],
            ):
                best_for_family = row
                best_detector = det
                best_eval_bundle = eb

        assert (
            best_for_family is not None
            and best_detector is not None
            and best_eval_bundle is not None
        )
        detail = summarize_at_threshold(
            eval_bundle=best_eval_bundle,
            threshold=float(best_for_family["selected_threshold"]),
            merge_gap_s=cfg.event_merge_gap_s,
            match_tolerance_s=cfg.event_match_tolerance_s,
            min_event_duration_s=cfg.min_event_duration_s,
        )
        bench = _benchmark_detector(best_detector, cal_split.sequences[0])

        family_winners[family] = {
            "winner": best_for_family,
            "detailed_breakdown": detail,
            "benchmark": bench,
            "sweep_rows": best_eval_bundle["sweep_rows"],
        }

        if tracker is not None:
            t_cfg = TrackingConfig(
                tracking_uri=uri,
                experiment_name=cfg.experiment_name,
                run_name=FAMILY_RUN_NAMES[family],
                model_domain="wellness_anomaly",
                seed=cfg.seed,
                purpose=f"Phase 4A statistical baseline family: {family}",
            )
            with tracker.start_run(
                t_cfg, lineage=[cal_split.lineage], stage="calibration_baseline"
            ) as r:
                r.log_params(
                    {
                        "detector_family": family,
                        "candidate_label": best_for_family["candidate_label"],
                        "selected_threshold": best_for_family["selected_threshold"],
                        "approved_features": json.dumps(cfg.approved_features),
                        "reference_dataset_identity": ref_split.lineage.dataset_identity,
                        "calibration_dataset_identity": cal_split.lineage.dataset_identity,
                        **{f"cfg_{k}": v for k, v in best_for_family["params"].items()},
                    }
                )
                r.log_metrics(
                    {
                        "calibration/point_f1": float(best_for_family["point_f1"]),
                        "calibration/point_precision": float(best_for_family["point_precision"]),
                        "calibration/point_recall": float(best_for_family["point_recall"]),
                        "calibration/event_recall": float(best_for_family["event_recall"]),
                        "calibration/background_flags_per_hour": float(
                            best_for_family["background_flags_per_hour"]
                        ),
                        "calibration/score_availability": float(
                            best_for_family["score_availability"]
                        ),
                        "runtime/per_observation_us": float(bench["per_observation_us"]),
                        "runtime/batch_median_ms": float(bench["batch_median_ms"]),
                    }
                )
                r.log_dict_artifact(family_winners[family], f"evaluation/{family}_report.json")
                mlflow_run_ids[family] = r.run_id

    # Overall selected baseline
    overall_family = max(
        family_winners.keys(),
        key=lambda f: (
            family_winners[f]["winner"]["met_background_budget"],
            family_winners[f]["winner"]["point_f1"],
            family_winners[f]["winner"]["event_recall"],
        ),
    )

    cal_report = {
        "reference_quality": ref_quality,
        "calibration_quality": cal_quality,
        "num_calibration_scenarios": len(scenarios),
        "all_candidates_summary": all_candidates_summary,
    }
    comp_report = {
        "selected_family": overall_family,
        "family_winners": family_winners,
    }
    bench_report = {family: family_winners[family]["benchmark"] for family in family_winners}
    eval_protocol = {
        "evaluation_split_accessed": False,
        "approved_features": cfg.approved_features,
        "event_merge_gap_s": cfg.event_merge_gap_s,
        "event_match_tolerance_s": cfg.event_match_tolerance_s,
        "min_event_duration_s": cfg.min_event_duration_s,
        "max_background_flags_per_hour": cfg.max_background_flags_per_hour,
    }

    release_dir = package_statistical_baseline(
        output_dir=Path(cfg.artifact_output_dir),
        version=cfg.artifact_version,
        selected_detector_name=family_winners[overall_family]["winner"]["candidate_label"],
        detector_config=family_winners[overall_family]["winner"],
        norm_params=norm_params,
        calibration_report=cal_report,
        comparison_report=comp_report,
        benchmark_report=bench_report,
        evaluation_protocol=eval_protocol,
        lineage=cal_split.lineage,
        mlflow_run_ids=mlflow_run_ids,
    )

    return {
        "release_dir": str(release_dir),
        "manifest_sha256": sha256_file(release_dir / "manifest.json"),
        "selected_family": overall_family,
        "selected_winner": family_winners[overall_family]["winner"],
        "family_winners": {k: v["winner"] for k, v in family_winners.items()},
        "mlflow_run_ids": mlflow_run_ids,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NASJ Wellness Phase 4A Anomaly Baseline CLI")
    parser.add_argument(
        "--config", type=Path, default=Path("configs/wellness/anomaly_baseline.yaml")
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path("data/processed/wellness/physiological/ppg_dalia/v0.1.2"),
    )
    parser.add_argument("--tracking-uri", type=str, default=None)
    parser.add_argument("--offline", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_anomaly_baseline_config(args.config)
    res = run_phase4a_experiments(
        cfg=cfg,
        dataset_dir=args.dataset,
        tracking_uri=args.tracking_uri,
        log_to_mlflow=not args.offline,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
