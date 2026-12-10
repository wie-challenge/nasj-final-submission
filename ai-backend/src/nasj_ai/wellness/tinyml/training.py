"""Reproducible CLI for Phase 3B Random Forest training, evaluation, and packaging."""

from __future__ import annotations

import argparse
import json
import tempfile
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from nasj_ai.mlops.config import TrackingConfig
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.wellness.tinyml.artifacts import save_rf_artifact_bundle
from nasj_ai.wellness.tinyml.data import load_activity_split
from nasj_ai.wellness.tinyml.evaluation import (
    DEVELOPMENT_LABELS,
    compute_multiclass_metrics,
)
from nasj_ai.wellness.tinyml.features import (
    FEATURE_SCHEMA_VERSION,
    extract_batch_features,
    feature_names,
)
from nasj_ai.wellness.tinyml.random_forest import (
    RandomForestTrainingConfig,
    compute_feature_importance_report,
    compute_original_activity_breakdown,
    compute_participant_multiclass_summary,
    evaluate_common_motion_projection,
    evaluate_confidence_rejection,
    load_rf_training_config,
    measure_rf_complexity,
    train_random_forest,
)


def run_rf_training_suite(
    *,
    cfg: RandomForestTrainingConfig,
    dataset_dir: Path,
    tracking_uri: str | None = None,
) -> dict[str, Any]:
    """Train all configured Random Forest candidates, log to MLflow, and package winners."""
    uri = tracking_uri or cfg.tracking_uri
    tracker = ExperimentTracker(uri)

    # Strictly load train and validation only; held-out test split is never touched.
    train_data = load_activity_split(
        dataset_dir, "train", expected_window_length=cfg.window_length, allow_test=False
    )
    val_data = load_activity_split(
        dataset_dir, "validation", expected_window_length=cfg.window_length, allow_test=False
    )

    # Pre-extract Feature Set A (68) and Feature Set B (77) once
    feat_cache: dict[bool, tuple[np.ndarray, np.ndarray, list[str]]] = {}
    for inc_temp in sorted({c.include_temporal_features for c in cfg.candidates}):
        X_tr = extract_batch_features(
            train_data.windows,
            sampling_frequency_hz=cfg.sampling_frequency_hz,
            include_temporal=inc_temp,
            include_fft=False,
        )
        X_va = extract_batch_features(
            val_data.windows,
            sampling_frequency_hz=cfg.sampling_frequency_hz,
            include_temporal=inc_temp,
            include_fft=False,
        )
        names = feature_names(include_temporal=inc_temp, include_fft=False)
        feat_cache[inc_temp] = (X_tr, X_va, names)

    label_mapping = {
        "A": "walking",
        "D": "stationary_proxy",
        "E": "stationary_proxy",
        "F": "manual_work_proxy",
        "Q": "manual_work_proxy",
        "S": "manual_work_proxy",
        "other_12_activities": "other",
    }

    candidate_summaries: list[dict[str, Any]] = []
    trained_objects: dict[str, dict[str, Any]] = {}

    for cand in cfg.candidates:
        X_tr, X_va, f_names = feat_cache[cand.include_temporal_features]
        clf, train_s = train_random_forest(
            X_tr, train_data.labels, cand, seed=cfg.seed, n_jobs=cfg.n_jobs
        )

        tr_pred = [str(p) for p in clf.predict(X_tr)]
        va_pred = [str(p) for p in clf.predict(X_va)]
        va_probs = clf.predict_proba(X_va)
        classes = [str(c) for c in clf.classes_]

        tr_mc = compute_multiclass_metrics(train_data.labels, tr_pred, labels=DEVELOPMENT_LABELS)
        va_mc = compute_multiclass_metrics(val_data.labels, va_pred, labels=DEVELOPMENT_LABELS)
        part_summary = compute_participant_multiclass_summary(
            val_data.labels, va_pred, val_data.participant_ids
        )
        orig_breakdown = compute_original_activity_breakdown(
            val_data.original_labels, val_data.labels, va_pred
        )
        motion_proj = evaluate_common_motion_projection(val_data.labels, va_pred)
        rejection_curve = evaluate_confidence_rejection(
            va_probs, classes, val_data.labels, cfg.confidence_thresholds
        )
        feat_imp = compute_feature_importance_report(
            clf, f_names, X_va, val_data.labels, seed=cfg.seed
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_model = Path(tmp) / "model.joblib"
            joblib.dump(clf, tmp_model, compress=3)
            model_bytes = tmp_model.stat().st_size

        complexity = measure_rf_complexity(clf, serialized_bytes=model_bytes, X_val=X_va)

        eval_report = {
            "run_name": cand.run_name,
            "feature_count": len(f_names),
            "training_duration_s": round(train_s, 3),
            "train_multiclass": tr_mc,
            "validation_multiclass": va_mc,
            "participant_summary": {
                k: v for k, v in part_summary.items() if k != "per_participant"
            },
            "original_activity_breakdown": orig_breakdown,
            "common_motion_projection": motion_proj,
            "confidence_rejection": rejection_curve,
            "feature_importance": feat_imp,
            "complexity": complexity,
        }

        t_cfg = TrackingConfig(
            tracking_uri=uri,
            experiment_name=cfg.experiment_name,
            run_name=cand.run_name,
            model_domain="wellness_activity",
            seed=cfg.seed,
            purpose=f"Phase 3B Random Forest candidate: {cand.run_name}",
        )
        with tracker.start_run(t_cfg, lineage=[val_data.lineage], stage="candidate_training") as r:
            r.log_params(
                {
                    "n_estimators": cand.n_estimators,
                    "max_depth": cand.max_depth,
                    "min_samples_leaf": cand.min_samples_leaf,
                    "min_samples_split": cand.min_samples_split,
                    "max_features": cand.max_features,
                    "class_weight": str(cand.class_weight),
                    "include_temporal_features": cand.include_temporal_features,
                    "feature_count": len(f_names),
                    "feature_schema_version": FEATURE_SCHEMA_VERSION,
                    "sklearn_version": pkg_version("scikit-learn"),
                }
            )
            r.log_metrics(
                {
                    "train/macro_f1": float(tr_mc["macro_f1"]),
                    "train/balanced_accuracy": float(tr_mc["balanced_accuracy"]),
                    "validation/accuracy": float(va_mc["accuracy"]),
                    "validation/macro_f1": float(va_mc["macro_f1"]),
                    "validation/balanced_accuracy": float(va_mc["balanced_accuracy"]),
                    "validation/weighted_f1": float(va_mc["weighted_f1"]),
                    "validation/manual_work_recall": float(
                        va_mc["per_class"]["manual_work_proxy"]["recall"]
                    ),
                    "validation/manual_work_precision": float(
                        va_mc["per_class"]["manual_work_proxy"]["precision"]
                    ),
                    "validation/participant_macro_f1_min": float(part_summary["macro_f1"]["min"]),
                    "validation/participant_macro_f1_median": float(
                        part_summary["macro_f1"]["median"]
                    ),
                    "validation/motion_proj_balanced_acc": float(
                        motion_proj["balanced_accuracy_full"]
                    ),
                    "complexity/total_nodes": float(complexity["total_nodes"]),
                    "complexity/serialized_bytes": float(complexity["serialized_joblib_bytes"]),
                    "performance/single_window_ms": float(complexity["single_window_inference_ms"]),
                    "performance/training_duration_s": float(round(train_s, 3)),
                }
            )
            r.log_dict_artifact(eval_report, "evaluation/rf_report.json")
            r.log_dict_artifact(part_summary, "evaluation/participant_report.json")
            r.log_dict_artifact(feat_imp, "evaluation/feature_importance.json")
            run_id = r.run_id
            exp_id = r.experiment_id

        summary = {
            "run_name": cand.run_name,
            "experiment_id": exp_id,
            "run_id": run_id,
            "feature_count": len(f_names),
            "n_estimators": cand.n_estimators,
            "max_depth": cand.max_depth,
            "class_weight": cand.class_weight,
            "total_nodes": complexity["total_nodes"],
            "serialized_joblib_bytes": complexity["serialized_joblib_bytes"],
            "single_window_inference_ms": complexity["single_window_inference_ms"],
            "train_macro_f1": tr_mc["macro_f1"],
            "validation_macro_f1": va_mc["macro_f1"],
            "validation_balanced_accuracy": va_mc["balanced_accuracy"],
            "validation_manual_work_recall": va_mc["per_class"]["manual_work_proxy"]["recall"],
            "worst_participant_macro_f1": part_summary["macro_f1"]["min"],
        }
        candidate_summaries.append(summary)
        trained_objects[cand.run_name] = {
            "clf": clf,
            "cand": cand,
            "f_names": f_names,
            "classes": classes,
            "eval_report": eval_report,
            "run_id": run_id,
            "summary": summary,
        }

    # Select best overall and best compact according to documented pre-registered policy
    best_overall = max(candidate_summaries, key=lambda s: float(s["validation_macro_f1"]))
    compact_pool = [
        s
        for s in candidate_summaries
        if s["total_nodes"] <= cfg.compact_max_total_nodes
        and s["serialized_joblib_bytes"] <= cfg.compact_max_serialized_bytes
    ]
    best_compact = (
        max(compact_pool, key=lambda s: float(s["validation_macro_f1"]))
        if compact_pool
        else min(candidate_summaries, key=lambda s: int(s["total_nodes"]))
    )

    out_root = Path(cfg.artifact_output_dir)
    packaged: dict[str, str] = {}
    for role, chosen in (("best_overall", best_overall), ("best_compact", best_compact)):
        obj = trained_objects[chosen["run_name"]]
        ver_tag = f"{cfg.artifact_version}-{role.replace('_', '-')}"
        saved_dir = save_rf_artifact_bundle(
            output_dir=out_root,
            version=ver_tag,
            artifact_name=chosen["run_name"],
            clf=obj["clf"],
            feat_names=obj["f_names"],
            class_labels=obj["classes"],
            training_config=obj["cand"].model_dump(mode="json"),
            evaluation_report=obj["eval_report"],
            lineage=val_data.lineage,
            mlflow_run_id=obj["run_id"],
            label_mapping=label_mapping,
        )
        packaged[role] = str(saved_dir)

    return {
        "dataset_identity": val_data.lineage.dataset_identity,
        "candidates": candidate_summaries,
        "selected": {
            "best_overall": best_overall,
            "best_compact": best_compact,
        },
        "packaged_artifacts": packaged,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nasj_ai.wellness.tinyml.training")
    parser.add_argument("--config", required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--tracking-uri", default=None)
    args = parser.parse_args(argv)
    cfg = load_rf_training_config(Path(args.config))
    res = run_rf_training_suite(
        cfg=cfg,
        dataset_dir=Path(args.dataset),
        tracking_uri=args.tracking_uri,
    )
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
