"""Random Forest candidate training, complexity, rejection, and feature-importance analysis."""

from __future__ import annotations

import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Literal

import numpy as np
import yaml
from pydantic import Field
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance

from nasj_ai.schemas.common import StrictModel
from nasj_ai.wellness.tinyml.evaluation import (
    DEVELOPMENT_LABELS,
    PROVISIONAL_MOTION_MAP,
    compute_multiclass_metrics,
)


class RandomForestCandidateConfig(StrictModel):
    """Hyperparameters and feature configuration for one Random Forest candidate."""

    run_name: str = Field(min_length=1, max_length=128)
    n_estimators: int = Field(ge=1, le=500)
    max_depth: int | None = Field(default=None, ge=1, le=64)
    min_samples_leaf: int = Field(default=1, ge=1, le=500)
    min_samples_split: int = Field(default=2, ge=2, le=500)
    max_features: Literal["sqrt", "log2"] | float = "sqrt"
    class_weight: Literal["balanced", "balanced_subsample"] | None = None
    include_temporal_features: bool = True


class RandomForestTrainingConfig(StrictModel):
    """Full configuration for bounded Phase 3B Random Forest training."""

    experiment_name: str = Field(default="nasj/wellness/activity-recognition", min_length=1)
    tracking_uri: str = Field(default="http://127.0.0.1:5000", min_length=5)
    seed: int = Field(default=42, ge=0)
    n_jobs: int = Field(default=4, ge=1, le=8)
    sampling_frequency_hz: float = Field(default=20.0, gt=0.0, le=1000.0)
    window_length: int = Field(default=40, ge=2, le=2000)
    artifact_output_dir: str = Field(
        default="models/artifacts/wellness/activity/random_forest", min_length=1
    )
    artifact_version: str = Field(default="v0.1.0", min_length=1, max_length=32)
    confidence_thresholds: list[float] = Field(min_length=1)
    compact_max_total_nodes: int = Field(default=30_000, ge=100)
    compact_max_serialized_bytes: int = Field(default=5_000_000, ge=1024)
    candidates: list[RandomForestCandidateConfig] = Field(min_length=1)


def load_rf_training_config(path: Path) -> RandomForestTrainingConfig:
    """Load RandomForestTrainingConfig from YAML."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return RandomForestTrainingConfig.model_validate(raw)


def train_random_forest(
    X_train: np.ndarray,
    y_train: list[str],
    candidate: RandomForestCandidateConfig,
    *,
    seed: int,
    n_jobs: int,
) -> tuple[RandomForestClassifier, float]:
    """Fit a deterministic RandomForestClassifier on training features only."""
    clf = RandomForestClassifier(
        n_estimators=candidate.n_estimators,
        max_depth=candidate.max_depth,
        min_samples_leaf=candidate.min_samples_leaf,
        min_samples_split=candidate.min_samples_split,
        max_features=candidate.max_features,
        class_weight=candidate.class_weight,
        random_state=seed,
        n_jobs=n_jobs,
    )
    t0 = time.perf_counter()
    clf.fit(X_train, y_train)
    duration_s = time.perf_counter() - t0
    return clf, duration_s


def measure_rf_complexity(
    clf: RandomForestClassifier,
    *,
    serialized_bytes: int,
    X_val: np.ndarray,
) -> dict[str, Any]:
    """Measure tree-structure complexity and host-machine inference latency."""
    depths = [int(est.tree_.max_depth) for est in clf.estimators_]
    node_counts = [int(est.tree_.node_count) for est in clf.estimators_]
    total_nodes = int(sum(node_counts))
    # Rough portable C struct estimate (~16 bytes per tree node)
    estimated_portable_bytes = total_nodes * 16

    t_b0 = time.perf_counter()
    _ = clf.predict(X_val)
    batch_ms = (time.perf_counter() - t_b0) * 1000.0
    batch_per_win_ms = batch_ms / max(1, len(X_val))

    sample = X_val[:1]
    t_s0 = time.perf_counter()
    for _ in range(50):
        _ = clf.predict(sample)
    single_ms = ((time.perf_counter() - t_s0) * 1000.0) / 50.0

    return {
        "n_estimators": len(clf.estimators_),
        "max_observed_depth": max(depths),
        "avg_tree_depth": round(float(np.mean(depths)), 2),
        "total_nodes": total_nodes,
        "serialized_joblib_bytes": serialized_bytes,
        "estimated_portable_c_bytes": estimated_portable_bytes,
        "batch_inference_ms_per_window": round(batch_per_win_ms, 6),
        "single_window_inference_ms": round(single_ms, 6),
    }


def evaluate_common_motion_projection(
    y_true_dev: list[str],
    y_pred_dev: list[str],
    *,
    rejected_mask: np.ndarray | None = None,
) -> dict[str, Any]:
    """Project 4-class predictions onto binary motion proxies with explicit abstentions."""
    active_total = active_hit = active_false_low = active_abstain = 0
    low_total = low_hit = low_false_active = low_abstain = 0
    manual_total = manual_false_low = 0
    other_total = other_active = other_low = other_abstain = 0

    for idx, (yt, yp) in enumerate(zip(y_true_dev, y_pred_dev, strict=True)):
        is_rejected = bool(rejected_mask[idx]) if rejected_mask is not None else False
        pred_proj = (
            "abstain"
            if (is_rejected or yp in ("other", "unknown"))
            else PROVISIONAL_MOTION_MAP.get(yp, "abstain")
        )
        true_proj = PROVISIONAL_MOTION_MAP.get(yt)

        if true_proj is None:
            other_total += 1
            if pred_proj == "active_motion":
                other_active += 1
            elif pred_proj == "low_motion":
                other_low += 1
            else:
                other_abstain += 1
            continue

        if true_proj == "active_motion":
            active_total += 1
            if pred_proj == "active_motion":
                active_hit += 1
            elif pred_proj == "low_motion":
                active_false_low += 1
            else:
                active_abstain += 1
            if yt == "manual_work_proxy":
                manual_total += 1
                if pred_proj == "low_motion":
                    manual_false_low += 1
        else:
            low_total += 1
            if pred_proj == "low_motion":
                low_hit += 1
            elif pred_proj == "active_motion":
                low_false_active += 1
            else:
                low_abstain += 1

    eligible_total = active_total + low_total
    abstentions = active_abstain + low_abstain
    accepted_total = eligible_total - abstentions
    active_recall = active_hit / active_total if active_total > 0 else 0.0
    low_recall = low_hit / low_total if low_total > 0 else 0.0
    accepted_active = active_total - active_abstain
    accepted_low = low_total - low_abstain
    active_recall_acc = active_hit / accepted_active if accepted_active > 0 else 0.0
    low_recall_acc = low_hit / accepted_low if accepted_low > 0 else 0.0
    manual_accepted = sum(
        1
        for idx, (yt, yp) in enumerate(zip(y_true_dev, y_pred_dev, strict=True))
        if yt == "manual_work_proxy"
        and not (bool(rejected_mask[idx]) if rejected_mask is not None else False)
        and yp not in ("other", "unknown")
    )
    manual_abstain = manual_total - manual_accepted

    return {
        "eligible_total": eligible_total,
        "accepted_total": accepted_total,
        "active_motion_recall_full": round(active_recall, 6),
        "low_motion_recall_full": round(low_recall, 6),
        "balanced_accuracy_full": round(0.5 * (active_recall + low_recall), 6),
        "active_motion_recall_accepted": round(active_recall_acc, 6),
        "low_motion_recall_accepted": round(low_recall_acc, 6),
        "balanced_accuracy_accepted": round(0.5 * (active_recall_acc + low_recall_acc), 6),
        "manual_work_false_low_motion_rate_full": round(
            manual_false_low / manual_total if manual_total > 0 else 0.0, 6
        ),
        "manual_work_false_low_motion_rate_accepted": round(
            manual_false_low / manual_accepted if manual_accepted > 0 else 0.0, 6
        ),
        "manual_work_abstention_rate": round(
            manual_abstain / manual_total if manual_total > 0 else 0.0, 6
        ),
        "false_active_rate_full": round(low_false_active / low_total if low_total > 0 else 0.0, 6),
        "false_active_rate_accepted": round(
            low_false_active / accepted_low if accepted_low > 0 else 0.0, 6
        ),
        "abstention_rate": round(abstentions / eligible_total if eligible_total > 0 else 0.0, 6),
        "coverage": round(accepted_total / eligible_total if eligible_total > 0 else 0.0, 6),
        "correct_prediction_coverage": round(
            (active_hit + low_hit) / eligible_total if eligible_total > 0 else 0.0, 6
        ),
        "other_class_total": other_total,
        "other_class_breakdown": {
            "active_motion": round(other_active / other_total if other_total > 0 else 0.0, 6),
            "low_motion": round(other_low / other_total if other_total > 0 else 0.0, 6),
            "abstain_or_other": round(other_abstain / other_total if other_total > 0 else 0.0, 6),
        },
    }


def evaluate_confidence_rejection(
    probs: np.ndarray,
    classes: list[str],
    y_true: list[str],
    thresholds: list[float],
) -> list[dict[str, Any]]:
    """Evaluate confidence-based rejection across predefined thresholds."""
    max_probs = np.max(probs, axis=1)
    pred_idx = np.argmax(probs, axis=1)
    raw_preds = [classes[int(i)] for i in pred_idx]
    n_total = len(y_true)

    results: list[dict[str, Any]] = []
    for thr in thresholds:
        accepted = max_probs >= thr
        n_acc = int(np.sum(accepted))
        acc_errors = sum(
            1 for idx, ok in enumerate(accepted) if ok and raw_preds[idx] != y_true[idx]
        )
        per_class_rej: dict[str, float] = {}
        for lbl in DEVELOPMENT_LABELS:
            lbl_indices = [i for i, yt in enumerate(y_true) if yt == lbl]
            if lbl_indices:
                per_class_rej[lbl] = round(
                    sum(1 for i in lbl_indices if not accepted[i]) / len(lbl_indices), 6
                )
            else:
                per_class_rej[lbl] = 0.0

        manual_indices = [i for i, yt in enumerate(y_true) if yt == "manual_work_proxy"]
        manual_recall_incl_rej = (
            sum(1 for i in manual_indices if accepted[i] and raw_preds[i] == "manual_work_proxy")
            / len(manual_indices)
            if manual_indices
            else 0.0
        )

        results.append(
            {
                "threshold": thr,
                "coverage": round(n_acc / n_total, 6),
                "rejection_rate": round(1.0 - (n_acc / n_total), 6),
                "accepted_error_rate": round(acc_errors / n_acc if n_acc > 0 else 0.0, 6),
                "manual_work_recall_including_rejected": round(manual_recall_incl_rej, 6),
                "per_class_rejection_rate": per_class_rej,
            }
        )
    return results


def compute_participant_multiclass_summary(
    y_true: list[str],
    y_pred: list[str],
    participant_ids: list[str],
) -> dict[str, Any]:
    """Compute per-participant macro F1, balanced accuracy, and manual_work_proxy recall."""
    by_pid: dict[str, tuple[list[str], list[str]]] = defaultdict(lambda: ([], []))
    for yt, yp, pid in zip(y_true, y_pred, participant_ids, strict=True):
        by_pid[pid][0].append(yt)
        by_pid[pid][1].append(yp)

    per_pid: dict[str, dict[str, float]] = {}
    f1s: list[float] = []
    bals: list[float] = []
    mw_recalls: list[float] = []

    for pid in sorted(by_pid.keys()):
        yt_p, yp_p = by_pid[pid]
        m = compute_multiclass_metrics(yt_p, yp_p, labels=DEVELOPMENT_LABELS)
        mw_rec = float(m["per_class"]["manual_work_proxy"]["recall"])
        per_pid[pid] = {
            "macro_f1": float(m["macro_f1"]),
            "balanced_accuracy": float(m["balanced_accuracy"]),
            "manual_work_recall": mw_rec,
        }
        f1s.append(float(m["macro_f1"]))
        bals.append(float(m["balanced_accuracy"]))
        mw_recalls.append(mw_rec)

    return {
        "num_participants": len(per_pid),
        "macro_f1": {
            "median": round(float(np.median(f1s)), 6),
            "min": round(float(np.min(f1s)), 6),
            "max": round(float(np.max(f1s)), 6),
            "std": round(float(np.std(f1s)), 6),
        },
        "balanced_accuracy": {
            "median": round(float(np.median(bals)), 6),
            "min": round(float(np.min(bals)), 6),
            "max": round(float(np.max(bals)), 6),
            "std": round(float(np.std(bals)), 6),
        },
        "manual_work_recall": {
            "median": round(float(np.median(mw_recalls)), 6),
            "min": round(float(np.min(mw_recalls)), 6),
            "max": round(float(np.max(mw_recalls)), 6),
            "std": round(float(np.std(mw_recalls)), 6),
        },
        "per_participant": per_pid,
    }


def compute_original_activity_breakdown(
    original_labels: list[str],
    y_true_dev: list[str],
    y_pred_dev: list[str],
) -> dict[str, dict[str, Any]]:
    """Compute per-original-WISDM-activity recall (e.g. typing, writing, folding)."""
    by_orig: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for orig, yt, yp in zip(original_labels, y_true_dev, y_pred_dev, strict=True):
        by_orig[orig].append((yt, yp))

    out: dict[str, dict[str, Any]] = {}
    for orig in sorted(by_orig.keys()):
        pairs = by_orig[orig]
        hits = sum(1 for yt, yp in pairs if yt == yp)
        out[orig] = {
            "target_class": pairs[0][0],
            "support": len(pairs),
            "recall": round(hits / len(pairs), 6),
        }
    return out


def compute_feature_importance_report(
    clf: RandomForestClassifier,
    feat_names: list[str],
    X_val: np.ndarray,
    y_val: list[str],
    *,
    seed: int,
    max_perm_samples: int = 4000,
) -> dict[str, Any]:
    """Compute impurity importance, accel/gyro share, and bounded permutation importance."""
    imp = np.asarray(clf.feature_importances_, dtype=np.float64)
    ranked_idx = np.argsort(imp)[::-1]
    top_impurity = [
        {"feature": feat_names[int(i)], "importance": round(float(imp[int(i)]), 6)}
        for i in ranked_idx[:15]
    ]

    accel_share = float(
        sum(
            imp[i]
            for i, n in enumerate(feat_names)
            if n.startswith("accel") or n == "motion_energy"
        )
    )
    gyro_share = float(sum(imp[i] for i, n in enumerate(feat_names) if n.startswith("gyro")))

    rng = np.random.default_rng(seed)
    n_sub = min(max_perm_samples, len(y_val))
    sub_idx = rng.choice(len(y_val), size=n_sub, replace=False)
    X_sub = X_val[sub_idx]
    y_sub = [y_val[int(i)] for i in sub_idx]
    perm = permutation_importance(
        clf, X_sub, y_sub, n_repeats=3, random_state=seed, scoring="f1_macro", n_jobs=2
    )
    perm_mean = np.asarray(perm.importances_mean, dtype=np.float64)
    perm_idx = np.argsort(perm_mean)[::-1]
    top_perm = [
        {"feature": feat_names[int(i)], "importance_mean": round(float(perm_mean[int(i)]), 6)}
        for i in perm_idx[:15]
    ]

    return {
        "accel_importance_share": round(accel_share, 6),
        "gyro_importance_share": round(gyro_share, 6),
        "top_15_impurity": top_impurity,
        "top_15_permutation_validation_subset": top_perm,
        "permutation_subset_size": n_sub,
    }
