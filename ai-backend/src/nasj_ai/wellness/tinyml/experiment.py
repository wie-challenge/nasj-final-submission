"""Standalone CLI for running Phase 3A WISDM baselines and logging to MLflow."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from nasj_ai.mlops.config import TrackingConfig
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.wellness.tinyml.baseline import (
    ImprovedMotionDetectorBaseline,
    MajorityClassBaseline,
    SimulatorMotionRuleBaseline,
)
from nasj_ai.wellness.tinyml.config import (
    ActivityBaselineConfig,
    load_activity_baseline_config,
)
from nasj_ai.wellness.tinyml.data import CHANNEL_ORDER, load_activity_split
from nasj_ai.wellness.tinyml.evaluation import (
    DEVELOPMENT_LABELS,
    PROVISIONAL_MOTION_MAP,
    compute_multiclass_metrics,
    evaluate_motion_detector,
)
from nasj_ai.wellness.tinyml.features import (
    FEATURE_SCHEMA_VERSION,
    extract_batch_features,
    feature_names,
)


def run_activity_baselines(
    *,
    cfg: ActivityBaselineConfig,
    dataset_dir: Path,
    tracking_uri: str | None = None,
) -> dict[str, Any]:
    """Execute Baselines A, B, and C on train/validation splits and log to MLflow."""
    uri = tracking_uri or cfg.tracking_uri
    tracker = ExperimentTracker(uri)

    # Strictly load train and validation only; final test split is never touched.
    train_data = load_activity_split(
        dataset_dir, "train", expected_window_length=cfg.window_length, allow_test=False
    )
    val_data = load_activity_split(
        dataset_dir, "validation", expected_window_length=cfg.window_length, allow_test=False
    )

    f_names = feature_names(
        include_temporal=cfg.include_temporal_features,
        include_fft=cfg.include_fft_features,
    )
    feature_spec = {
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "num_features": len(f_names),
        "feature_names": f_names,
        "channels": list(CHANNEL_ORDER),
        "sampling_frequency_hz": cfg.sampling_frequency_hz,
        "window_length": cfg.window_length,
        "include_temporal_features": cfg.include_temporal_features,
        "include_fft_features": cfg.include_fft_features,
        "feature_buffer_bytes_float64": len(f_names) * 8,
        "feature_buffer_bytes_float32": len(f_names) * 4,
    }

    # Measure host-machine feature extraction latency on validation windows
    t0 = time.perf_counter()
    _ = extract_batch_features(
        val_data.windows,
        sampling_frequency_hz=cfg.sampling_frequency_hz,
        include_temporal=cfg.include_temporal_features,
        include_fft=cfg.include_fft_features,
        motion_deviation_g=cfg.simulator_motion_deviation_g,
    )
    feat_ms_total = (time.perf_counter() - t0) * 1000.0
    feat_ms_per_win = feat_ms_total / len(val_data.windows)

    known_limitations = [
        "WISDM labels are general ADL proxies, not verified Tunisian artisan work or rest.",
        "Host-machine latency measurements are not actual ESP32-S3 inference timings.",
        "Final held-out test split was excluded from baseline development and selection.",
    ]

    results: dict[str, Any] = {
        "dataset_identity": val_data.lineage.dataset_identity,
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "num_features": len(f_names),
        "runs": {},
    }

    # --- Baseline A: Majority-class classifier ---
    maj = MajorityClassBaseline()
    majority_lbl = maj.fit(train_data.labels)
    t_inf0 = time.perf_counter()
    train_pred_a = maj.predict(len(train_data.labels))
    val_pred_a = maj.predict(len(val_data.labels))
    inf_ms_a = ((time.perf_counter() - t_inf0) * 1000.0) / (
        len(train_data.labels) + len(val_data.labels)
    )
    train_metrics_a = compute_multiclass_metrics(
        train_data.labels, train_pred_a, labels=DEVELOPMENT_LABELS
    )
    val_metrics_a = compute_multiclass_metrics(
        val_data.labels, val_pred_a, labels=DEVELOPMENT_LABELS
    )

    cfg_a = TrackingConfig(
        tracking_uri=uri,
        experiment_name=cfg.experiment_name,
        run_name="activity-majority-class-baseline-v1",
        model_domain="wellness_activity",
        seed=cfg.seed,
        purpose="Baseline A: majority-class 4-class activity benchmark",
    )
    with tracker.start_run(cfg_a, lineage=[val_data.lineage], stage="baseline") as run_a:
        run_a.log_params(
            {
                "baseline_type": "majority_class",
                "majority_class": majority_lbl,
                "feature_schema_version": FEATURE_SCHEMA_VERSION,
                "train_windows": len(train_data.labels),
                "validation_windows": len(val_data.labels),
                "validation_participants": len(set(val_data.participant_ids)),
            }
        )
        run_a.log_metrics(
            {
                "train/accuracy": float(train_metrics_a["accuracy"]),
                "train/macro_f1": float(train_metrics_a["macro_f1"]),
                "validation/accuracy": float(val_metrics_a["accuracy"]),
                "validation/balanced_accuracy": float(val_metrics_a["balanced_accuracy"]),
                "validation/macro_f1": float(val_metrics_a["macro_f1"]),
                "validation/weighted_f1": float(val_metrics_a["weighted_f1"]),
                "performance/rule_inference_latency_ms": inf_ms_a,
            }
        )
        run_a.log_dict_artifact(feature_spec, "features/spec.json")
        run_a.log_dict_artifact(
            {"train": train_metrics_a, "validation": val_metrics_a},
            "evaluation/multiclass_report.json",
        )
        run_a.log_dict_artifact(known_limitations, "evaluation/known_limitations.json")
        results["runs"]["baseline_a_majority"] = {
            "experiment_id": run_a.experiment_id,
            "run_id": run_a.run_id,
            "majority_class": majority_lbl,
            "train": train_metrics_a,
            "validation": val_metrics_a,
        }

    # --- Baseline B: Original simulator motion rule ---
    sim_rule = SimulatorMotionRuleBaseline(
        motion_deviation_g=cfg.simulator_motion_deviation_g,
        active_fraction_threshold=cfg.simulator_active_fraction_threshold,
    )
    t_b0 = time.perf_counter()
    train_pred_b = sim_rule.predict(train_data.windows, train_data.valid_mask)
    val_pred_b = sim_rule.predict(val_data.windows, val_data.valid_mask)
    inf_ms_b = ((time.perf_counter() - t_b0) * 1000.0) / (
        len(train_data.windows) + len(val_data.windows)
    )
    train_metrics_b = evaluate_motion_detector(
        train_data.labels, train_pred_b, train_data.participant_ids
    )
    val_metrics_b = evaluate_motion_detector(val_data.labels, val_pred_b, val_data.participant_ids)

    cfg_b = TrackingConfig(
        tracking_uri=uri,
        experiment_name=cfg.experiment_name,
        run_name="activity-original-motion-rule-v1",
        model_domain="wellness_activity",
        seed=cfg.seed,
        purpose="Baseline B: iot/simulator acceleration-magnitude threshold reproduction",
    )
    with tracker.start_run(cfg_b, lineage=[val_data.lineage], stage="baseline") as run_b:
        run_b.log_params(
            {
                "baseline_type": "simulator_motion_rule",
                "motion_deviation_g": cfg.simulator_motion_deviation_g,
                "active_fraction_threshold": cfg.simulator_active_fraction_threshold,
                "feature_schema_version": FEATURE_SCHEMA_VERSION,
                "evaluation_mapping": json.dumps(PROVISIONAL_MOTION_MAP, sort_keys=True),
                "validation_windows": len(val_data.windows),
                "validation_participants": len(set(val_data.participant_ids)),
            }
        )
        run_b.log_metrics(
            {
                "train/balanced_accuracy": float(train_metrics_b["balanced_accuracy"]),
                "validation/active_motion_recall": float(val_metrics_b["active_motion_recall"]),
                "validation/low_motion_recall": float(val_metrics_b["low_motion_recall"]),
                "validation/balanced_accuracy": float(val_metrics_b["balanced_accuracy"]),
                "validation/false_active_rate": float(val_metrics_b["false_active_rate"]),
                "validation/false_low_motion_rate": float(val_metrics_b["false_low_motion_rate"]),
                "validation/manual_work_low_motion_failure_rate": float(
                    val_metrics_b["manual_work_low_motion_failure_rate"]
                ),
                "validation/unknown_rate": float(val_metrics_b["unknown_rate"]),
                "performance/feature_extraction_latency_ms": feat_ms_per_win,
                "performance/rule_inference_latency_ms": inf_ms_b,
            }
        )
        run_b.log_dict_artifact(
            {"train": train_metrics_b, "validation": val_metrics_b},
            "evaluation/motion_report.json",
        )
        run_b.log_dict_artifact(known_limitations, "evaluation/known_limitations.json")
        results["runs"]["baseline_b_simulator"] = {
            "experiment_id": run_b.experiment_id,
            "run_id": run_b.run_id,
            "train": train_metrics_b,
            "validation": val_metrics_b,
        }

    # --- Baseline C: Improved deterministic motion detector (select on validation) ---
    candidate_reports: list[dict[str, Any]] = []
    best_candidate = None
    best_val_metrics: dict[str, Any] = {}
    best_train_metrics: dict[str, Any] = {}
    best_score = -1.0
    best_inf_ms = 0.0

    for cand in cfg.candidate_thresholds:
        det = ImprovedMotionDetectorBaseline(cand)
        t_c0 = time.perf_counter()
        tr_pred = det.predict(train_data.windows, train_data.valid_mask)
        va_pred = det.predict(val_data.windows, val_data.valid_mask)
        inf_ms_c = ((time.perf_counter() - t_c0) * 1000.0) / (
            len(train_data.windows) + len(val_data.windows)
        )
        tr_m = evaluate_motion_detector(train_data.labels, tr_pred, train_data.participant_ids)
        va_m = evaluate_motion_detector(val_data.labels, va_pred, val_data.participant_ids)
        candidate_reports.append(
            {
                "candidate": cand.model_dump(mode="json"),
                "train_balanced_accuracy": tr_m["balanced_accuracy"],
                "validation_balanced_accuracy": va_m["balanced_accuracy"],
                "validation_active_motion_recall": va_m["active_motion_recall"],
                "validation_low_motion_recall": va_m["low_motion_recall"],
                "validation_manual_work_low_motion_failure_rate": va_m[
                    "manual_work_low_motion_failure_rate"
                ],
            }
        )
        if float(va_m["balanced_accuracy"]) > best_score:
            best_score = float(va_m["balanced_accuracy"])
            best_candidate = cand
            best_train_metrics = tr_m
            best_val_metrics = va_m
            best_inf_ms = inf_ms_c

    assert best_candidate is not None
    cfg_c = TrackingConfig(
        tracking_uri=uri,
        experiment_name=cfg.experiment_name,
        run_name="activity-improved-motion-rule-v1",
        model_domain="wellness_activity",
        seed=cfg.seed,
        purpose="Baseline C: improved accel+gyro deterministic motion detector",
    )
    with tracker.start_run(cfg_c, lineage=[val_data.lineage], stage="baseline") as run_c:
        run_c.log_params(
            {
                "baseline_type": "improved_motion_detector",
                "selected_candidate": best_candidate.name,
                "accel_dev_g": best_candidate.accel_dev_g,
                "min_active_fraction": best_candidate.min_active_fraction,
                "min_gyro_mag_dps": best_candidate.min_gyro_mag_dps,
                "min_accel_std_g": best_candidate.min_accel_std_g,
                "feature_schema_version": FEATURE_SCHEMA_VERSION,
                "validation_windows": len(val_data.windows),
                "validation_participants": len(set(val_data.participant_ids)),
            }
        )
        run_c.log_metrics(
            {
                "train/balanced_accuracy": float(best_train_metrics["balanced_accuracy"]),
                "validation/active_motion_recall": float(best_val_metrics["active_motion_recall"]),
                "validation/low_motion_recall": float(best_val_metrics["low_motion_recall"]),
                "validation/balanced_accuracy": float(best_val_metrics["balanced_accuracy"]),
                "validation/false_active_rate": float(best_val_metrics["false_active_rate"]),
                "validation/false_low_motion_rate": float(
                    best_val_metrics["false_low_motion_rate"]
                ),
                "validation/manual_work_low_motion_failure_rate": float(
                    best_val_metrics["manual_work_low_motion_failure_rate"]
                ),
                "validation/unknown_rate": float(best_val_metrics["unknown_rate"]),
                "performance/feature_extraction_latency_ms": feat_ms_per_win,
                "performance/rule_inference_latency_ms": best_inf_ms,
                "performance/combined_latency_ms": feat_ms_per_win + best_inf_ms,
            }
        )
        run_c.log_dict_artifact(feature_spec, "features/spec.json")
        run_c.log_dict_artifact(candidate_reports, "evaluation/threshold_comparison.json")
        run_c.log_dict_artifact(
            {"train": best_train_metrics, "validation": best_val_metrics},
            "evaluation/motion_report.json",
        )
        run_c.log_dict_artifact(
            {
                "host_note": "Host-machine measurements only; not actual ESP32-S3 performance.",
                "feature_extraction_ms_per_window": round(feat_ms_per_win, 6),
                "rule_inference_ms_per_window": round(best_inf_ms, 6),
                "feature_buffer_bytes_float32": feature_spec["feature_buffer_bytes_float32"],
                "feature_buffer_bytes_float64": feature_spec["feature_buffer_bytes_float64"],
            },
            "evaluation/runtime_benchmark.json",
        )
        run_c.log_dict_artifact(known_limitations, "evaluation/known_limitations.json")
        results["runs"]["baseline_c_improved"] = {
            "experiment_id": run_c.experiment_id,
            "run_id": run_c.run_id,
            "selected_candidate": best_candidate.model_dump(mode="json"),
            "train": best_train_metrics,
            "validation": best_val_metrics,
            "candidates": candidate_reports,
        }

    results["runtime"] = {
        "feature_extraction_ms_per_window": round(feat_ms_per_win, 6),
        "feature_buffer_bytes_float32": feature_spec["feature_buffer_bytes_float32"],
        "feature_buffer_bytes_float64": feature_spec["feature_buffer_bytes_float64"],
    }
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nasj_ai.wellness.tinyml.experiment")
    parser.add_argument("--config", required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--tracking-uri", default=None)
    args = parser.parse_args(argv)
    cfg = load_activity_baseline_config(Path(args.config))
    res = run_activity_baselines(
        cfg=cfg,
        dataset_dir=Path(args.dataset),
        tracking_uri=args.tracking_uri,
    )
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
