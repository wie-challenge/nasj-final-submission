"""Reproducible CLI for Phase 3C lightweight MLP training, parity check, and packaging."""

from __future__ import annotations

import argparse
import json
import tempfile
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Any

import joblib

from nasj_ai.mlops.config import TrackingConfig
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.wellness.tinyml.artifacts import save_mlp_artifact_bundle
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
from nasj_ai.wellness.tinyml.mlp import (
    MLPTrainingConfig,
    apply_standardizer,
    compute_balanced_sample_weights,
    compute_mlp_complexity,
    fit_standardizer,
    load_mlp_training_config,
    train_mlp,
    verify_portable_parity,
)
from nasj_ai.wellness.tinyml.random_forest import (
    compute_original_activity_breakdown,
    compute_participant_multiclass_summary,
    evaluate_common_motion_projection,
    evaluate_confidence_rejection,
)


def run_mlp_training_suite(
    *,
    cfg: MLPTrainingConfig,
    dataset_dir: Path,
    tracking_uri: str | None = None,
) -> dict[str, Any]:
    """Train all configured MLP candidates, run seed sensitivity, and package winners."""
    uri = tracking_uri or cfg.tracking_uri
    tracker = ExperimentTracker(uri)

    train_data = load_activity_split(
        dataset_dir, "train", expected_window_length=cfg.window_length, allow_test=False
    )
    val_data = load_activity_split(
        dataset_dir, "validation", expected_window_length=cfg.window_length, allow_test=False
    )

    sample_weights, train_counts, class_weights = compute_balanced_sample_weights(train_data.labels)

    # Pre-extract and standardize Feature Set A (68) and B (77) using training-only stats
    feat_cache: dict[bool, tuple[Any, ...]] = {}
    for inc_temp in sorted({c.include_temporal_features for c in cfg.candidates}):
        X_tr_raw = extract_batch_features(
            train_data.windows,
            sampling_frequency_hz=cfg.sampling_frequency_hz,
            include_temporal=inc_temp,
            include_fft=False,
        )
        X_va_raw = extract_batch_features(
            val_data.windows,
            sampling_frequency_hz=cfg.sampling_frequency_hz,
            include_temporal=inc_temp,
            include_fft=False,
        )
        mean, scale = fit_standardizer(X_tr_raw)
        X_tr = apply_standardizer(X_tr_raw, mean, scale)
        X_va = apply_standardizer(X_va_raw, mean, scale)
        names = feature_names(include_temporal=inc_temp, include_fft=False)
        feat_cache[inc_temp] = (X_tr_raw, X_va_raw, X_tr, X_va, mean, scale, names)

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
        _, X_va_raw, X_tr, X_va, mean, scale, f_names = feat_cache[cand.include_temporal_features]
        sw = sample_weights if cand.use_sample_weight else None
        clf, train_s = train_mlp(X_tr, train_data.labels, cand, seed=cfg.seed, sample_weight=sw)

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
        parity = verify_portable_parity(
            clf, X_va_raw[: min(500, len(X_va_raw))], mean=mean, scale=scale
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_model = Path(tmp) / "model.joblib"
            joblib.dump(clf, tmp_model, compress=3)
            model_bytes = tmp_model.stat().st_size

        complexity = compute_mlp_complexity(clf, serialized_bytes=model_bytes, X_val_scaled=X_va)

        eval_report = {
            "run_name": cand.run_name,
            "feature_count": len(f_names),
            "training_duration_s": round(train_s, 3),
            "class_counts_train": train_counts,
            "class_weights_used": class_weights if cand.use_sample_weight else None,
            "train_multiclass": tr_mc,
            "validation_multiclass": va_mc,
            "participant_summary": {
                k: v for k, v in part_summary.items() if k != "per_participant"
            },
            "original_activity_breakdown": orig_breakdown,
            "common_motion_projection": motion_proj,
            "confidence_rejection": rejection_curve,
            "portable_parity": parity,
            "complexity": complexity,
            "loss_curve": [round(float(x), 6) for x in clf.loss_curve_],
        }

        t_cfg = TrackingConfig(
            tracking_uri=uri,
            experiment_name=cfg.experiment_name,
            run_name=cand.run_name,
            model_domain="wellness_activity",
            seed=cfg.seed,
            purpose=f"Phase 3C MLP candidate: {cand.run_name}",
        )
        with tracker.start_run(t_cfg, lineage=[val_data.lineage], stage="candidate_training") as r:
            r.log_params(
                {
                    "hidden_layer_sizes": json.dumps(cand.hidden_layer_sizes),
                    "activation": "relu",
                    "solver": "adam",
                    "learning_rate_init": cand.learning_rate_init,
                    "batch_size": cand.batch_size,
                    "alpha": cand.alpha,
                    "max_iter": cand.max_iter,
                    "use_sample_weight": cand.use_sample_weight,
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
                    "train/final_loss": float(complexity["final_loss"]),
                    "train/n_iter": float(complexity["n_iter"]),
                    "validation/accuracy": float(va_mc["accuracy"]),
                    "validation/macro_f1": float(va_mc["macro_f1"]),
                    "validation/balanced_accuracy": float(va_mc["balanced_accuracy"]),
                    "validation/weighted_f1": float(va_mc["weighted_f1"]),
                    "validation/manual_work_recall": float(
                        va_mc["per_class"]["manual_work_proxy"]["recall"]
                    ),
                    "validation/participant_macro_f1_min": float(part_summary["macro_f1"]["min"]),
                    "validation/participant_macro_f1_median": float(
                        part_summary["macro_f1"]["median"]
                    ),
                    "validation/motion_proj_balanced_acc": float(
                        motion_proj["balanced_accuracy_full"]
                    ),
                    "complexity/trainable_parameters": float(complexity["trainable_parameters"]),
                    "complexity/float32_param_bytes": float(complexity["float32_param_bytes"]),
                    "complexity/macs_per_inference": float(complexity["macs_per_inference"]),
                    "performance/single_window_ms": float(complexity["single_window_inference_ms"]),
                    "performance/training_duration_s": float(round(train_s, 3)),
                }
            )
            r.log_dict_artifact(eval_report, "evaluation/mlp_report.json")
            r.log_dict_artifact(part_summary, "evaluation/participant_report.json")
            r.log_dict_artifact(
                {"mean": mean.tolist(), "scale": scale.tolist(), "features": f_names},
                "preprocessing/scaler.json",
            )
            run_id = r.run_id
            exp_id = r.experiment_id

        summary = {
            "run_name": cand.run_name,
            "experiment_id": exp_id,
            "run_id": run_id,
            "hidden_layer_sizes": cand.hidden_layer_sizes,
            "feature_count": len(f_names),
            "trainable_parameters": complexity["trainable_parameters"],
            "float32_param_bytes": complexity["float32_param_bytes"],
            "int8_est_bytes": complexity["estimated_int8_weight_plus_int32_bias_bytes"],
            "macs_per_inference": complexity["macs_per_inference"],
            "use_sample_weight": cand.use_sample_weight,
            "n_iter": complexity["n_iter"],
            "final_loss": complexity["final_loss"],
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
            "mean": mean,
            "scale": scale,
            "f_names": f_names,
            "classes": classes,
            "eval_report": eval_report,
            "run_id": run_id,
            "summary": summary,
        }

    best_overall = max(candidate_summaries, key=lambda s: float(s["validation_macro_f1"]))
    compact_pool = [
        s for s in candidate_summaries if int(s["trainable_parameters"]) <= cfg.compact_max_params
    ]
    best_compact = (
        max(compact_pool, key=lambda s: float(s["validation_macro_f1"]))
        if compact_pool
        else min(candidate_summaries, key=lambda s: int(s["trainable_parameters"]))
    )

    # Seed sensitivity on selected architectures (without changing primary selection)
    sensitivity: dict[str, list[dict[str, Any]]] = {}
    for role, chosen in (("best_overall", best_overall), ("best_compact", best_compact)):
        obj = trained_objects[chosen["run_name"]]
        cand = obj["cand"]
        _, _, X_tr, X_va, _, _, _ = feat_cache[cand.include_temporal_features]
        sw = sample_weights if cand.use_sample_weight else None
        runs_s: list[dict[str, Any]] = [
            {
                "seed": cfg.seed,
                "validation_macro_f1": chosen["validation_macro_f1"],
                "validation_balanced_accuracy": chosen["validation_balanced_accuracy"],
            }
        ]
        for s_seed in cfg.sensitivity_seeds:
            clf_s, _ = train_mlp(X_tr, train_data.labels, cand, seed=s_seed, sample_weight=sw)
            va_p_s = [str(p) for p in clf_s.predict(X_va)]
            m_s = compute_multiclass_metrics(val_data.labels, va_p_s, labels=DEVELOPMENT_LABELS)
            runs_s.append(
                {
                    "seed": s_seed,
                    "validation_macro_f1": m_s["macro_f1"],
                    "validation_balanced_accuracy": m_s["balanced_accuracy"],
                }
            )
        sensitivity[role] = runs_s

    out_root = Path(cfg.artifact_output_dir)
    packaged: dict[str, str] = {}
    for role, chosen in (("best_overall", best_overall), ("best_compact", best_compact)):
        obj = trained_objects[chosen["run_name"]]
        ver_tag = f"{cfg.artifact_version}-{role.replace('_', '-')}"
        saved_dir = save_mlp_artifact_bundle(
            output_dir=out_root,
            version=ver_tag,
            artifact_name=chosen["run_name"],
            clf=obj["clf"],
            scaler_mean=obj["mean"],
            scaler_scale=obj["scale"],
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
        "seed_sensitivity": sensitivity,
        "packaged_artifacts": packaged,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nasj_ai.wellness.tinyml.mlp_training")
    parser.add_argument("--config", required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--tracking-uri", default=None)
    args = parser.parse_args(argv)
    cfg = load_mlp_training_config(Path(args.config))
    res = run_mlp_training_suite(
        cfg=cfg,
        dataset_dir=Path(args.dataset),
        tracking_uri=args.tracking_uri,
    )
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
