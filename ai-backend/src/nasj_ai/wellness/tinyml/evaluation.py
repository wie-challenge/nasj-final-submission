"""Multiclass and motion-detection evaluation metrics with participant-level reporting."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

import numpy as np

DEVELOPMENT_LABELS: tuple[str, ...] = (
    "walking",
    "manual_work_proxy",
    "stationary_proxy",
    "other",
)

PROVISIONAL_MOTION_MAP: dict[str, str] = {
    "walking": "active_motion",
    "manual_work_proxy": "active_motion",
    "stationary_proxy": "low_motion",
}


def compute_multiclass_metrics(
    y_true: list[str],
    y_pred: list[str],
    *,
    labels: tuple[str, ...] = DEVELOPMENT_LABELS,
) -> dict[str, Any]:
    """Compute multiclass accuracy, balanced accuracy, macro/weighted F1, and confusion matrix."""
    if len(y_true) != len(y_pred) or not y_true:
        raise ValueError("y_true and y_pred must be non-empty and equal length")

    idx_map = {lbl: i for i, lbl in enumerate(labels)}
    k = len(labels)
    cm = np.zeros((k, k), dtype=np.int64)
    for yt, yp in zip(y_true, y_pred, strict=True):
        cm[idx_map[yt], idx_map[yp]] += 1

    total = len(y_true)
    accuracy = float(np.trace(cm) / total)
    per_class: dict[str, dict[str, float | int]] = {}
    recalls: list[float] = []
    precisions: list[float] = []
    f1s: list[float] = []
    supports: list[int] = []

    for i, lbl in enumerate(labels):
        tp = int(cm[i, i])
        fp = int(np.sum(cm[:, i]) - tp)
        fn = int(np.sum(cm[i, :]) - tp)
        support = int(np.sum(cm[i, :]))
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        per_class[lbl] = {
            "precision": round(prec, 6),
            "recall": round(rec, 6),
            "f1": round(f1, 6),
            "support": support,
        }
        if support > 0:
            recalls.append(rec)
        precisions.append(prec)
        f1s.append(f1)
        supports.append(support)

    balanced_acc = float(np.mean(recalls)) if recalls else 0.0
    macro_prec = float(np.mean(precisions))
    macro_rec = float(np.mean([float(per_class[lbl]["recall"]) for lbl in labels]))
    macro_f1 = float(np.mean(f1s))
    weighted_f1 = float(np.average(f1s, weights=supports)) if sum(supports) > 0 else 0.0

    return {
        "labels": list(labels),
        "accuracy": round(accuracy, 6),
        "balanced_accuracy": round(balanced_acc, 6),
        "macro_precision": round(macro_prec, 6),
        "macro_recall": round(macro_rec, 6),
        "macro_f1": round(macro_f1, 6),
        "weighted_f1": round(weighted_f1, 6),
        "per_class": per_class,
        "confusion_matrix": cm.tolist(),
    }


def evaluate_motion_detector(
    y_true_dev: list[str],
    y_pred_motion: list[str],
    participant_ids: list[str],
) -> dict[str, Any]:
    """Evaluate binary motion detector on active/low proxies and report 'other' separately."""
    if not (len(y_true_dev) == len(y_pred_motion) == len(participant_ids)) or not y_true_dev:
        raise ValueError("Inputs must be non-empty and equal length")

    active_total = active_hit = active_false_low = 0
    low_total = low_hit = low_false_active = 0
    manual_total = manual_false_low = 0
    other_counts: Counter[str] = Counter()
    unknown_count = 0

    by_participant: dict[str, dict[str, int]] = defaultdict(
        lambda: {"active_total": 0, "active_hit": 0, "low_total": 0, "low_hit": 0}
    )

    for yt, yp, pid in zip(y_true_dev, y_pred_motion, participant_ids, strict=True):
        if yp == "unknown":
            unknown_count += 1
        proxy = PROVISIONAL_MOTION_MAP.get(yt)
        if proxy is None:
            other_counts[yp] += 1
            continue

        if proxy == "active_motion":
            active_total += 1
            by_participant[pid]["active_total"] += 1
            if yp == "active_motion":
                active_hit += 1
                by_participant[pid]["active_hit"] += 1
            elif yp == "low_motion":
                active_false_low += 1
            if yt == "manual_work_proxy":
                manual_total += 1
                if yp == "low_motion":
                    manual_false_low += 1
        elif proxy == "low_motion":
            low_total += 1
            by_participant[pid]["low_total"] += 1
            if yp == "low_motion":
                low_hit += 1
                by_participant[pid]["low_hit"] += 1
            elif yp == "active_motion":
                low_false_active += 1

    active_recall = active_hit / active_total if active_total > 0 else 0.0
    low_recall = low_hit / low_total if low_total > 0 else 0.0
    balanced_acc = 0.5 * (active_recall + low_recall)
    false_active_rate = low_false_active / low_total if low_total > 0 else 0.0
    false_low_rate = active_false_low / active_total if active_total > 0 else 0.0
    manual_low_fail = manual_false_low / manual_total if manual_total > 0 else 0.0
    total_n = len(y_true_dev)
    unknown_rate = unknown_count / total_n

    part_bal_accs: list[float] = []
    for counts in by_participant.values():
        ar = counts["active_hit"] / counts["active_total"] if counts["active_total"] > 0 else 0.0
        lr = counts["low_hit"] / counts["low_total"] if counts["low_total"] > 0 else 0.0
        part_bal_accs.append(0.5 * (ar + lr))

    other_total = sum(other_counts.values())
    other_rates = {
        k: round(other_counts.get(k, 0) / other_total, 6) if other_total > 0 else 0.0
        for k in ("active_motion", "low_motion", "unknown")
    }

    return {
        "active_motion_recall": round(active_recall, 6),
        "low_motion_recall": round(low_recall, 6),
        "balanced_accuracy": round(balanced_acc, 6),
        "false_active_rate": round(false_active_rate, 6),
        "false_low_motion_rate": round(false_low_rate, 6),
        "manual_work_low_motion_failure_rate": round(manual_low_fail, 6),
        "unknown_rate": round(unknown_rate, 6),
        "valid_coverage": round(1.0 - unknown_rate, 6),
        "other_class_count": other_total,
        "other_class_breakdown": other_rates,
        "participant_balanced_accuracy": {
            "num_participants": len(part_bal_accs),
            "median": round(float(np.median(part_bal_accs)), 6),
            "min": round(float(np.min(part_bal_accs)), 6),
            "max": round(float(np.max(part_bal_accs)), 6),
            "std": round(float(np.std(part_bal_accs)), 6),
        },
    }
