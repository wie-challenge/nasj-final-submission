"""Point-level, original-vs-derivative, and participant-level anomaly evaluation."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from nasj_ai.wellness.anomaly.calibration import (
    NUMERICAL_ANOMALY_TYPES,
    ControlledAnomalyScenario,
)
from nasj_ai.wellness.anomaly.data import LoadedPhysiologicalSplit
from nasj_ai.wellness.anomaly.events import evaluate_events
from nasj_ai.wellness.anomaly.statistical import AnomalyDetector


def compute_point_metrics(
    *,
    y_true: np.ndarray,
    scores: np.ndarray,
    score_available: np.ndarray,
    threshold: float,
) -> dict[str, Any]:
    """Compute point-level metrics with explicit denominators (no point-adjustment)."""
    n_total = len(y_true)
    n_avail = int(np.sum(score_available))
    availability = n_avail / n_total if n_total > 0 else 0.0

    y_pred = np.zeros(n_total, dtype=bool)
    y_pred[score_available] = scores[score_available] >= threshold

    # Full-denominator counts (unavailable scores count as negative predictions)
    tp = int(np.sum(y_true & y_pred))
    fp = int(np.sum((~y_true) & y_pred))
    fn = int(np.sum(y_true & (~y_pred)))
    tn = int(np.sum((~y_true) & (~y_pred)))

    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    prevalence = float(np.mean(y_true)) if n_total > 0 else 0.0

    pr_auc: float | None = None
    roc_auc: float | None = None
    if n_avail > 0 and len(np.unique(y_true[score_available])) == 2:
        pr_auc = round(
            float(average_precision_score(y_true[score_available], scores[score_available])), 6
        )
        roc_auc = round(float(roc_auc_score(y_true[score_available], scores[score_available])), 6)

    return {
        "total_points": n_total,
        "scored_points": n_avail,
        "score_availability": round(availability, 6),
        "positive_prevalence": round(prevalence, 6),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(prec, 6),
        "recall": round(rec, 6),
        "f1": round(f1, 6),
        "fpr": round(fpr, 6),
        "pr_auc_on_scored": pr_auc,
        "roc_auc_on_scored": roc_auc,
    }


def evaluate_detector_on_calibration(
    *,
    detector: AnomalyDetector,
    cal_split: LoadedPhysiologicalSplit,
    scenarios: list[ControlledAnomalyScenario],
    thresholds: list[float],
    merge_gap_s: int = 5,
    match_tolerance_s: int = 10,
    min_event_duration_s: int = 1,
) -> dict[str, Any]:
    """Evaluate detector on unmodified calibration recordings and controlled derivatives."""
    # 1. Score unmodified original calibration sequences
    orig_outputs = [detector.score_sequence(seq) for seq in cal_split.sequences]

    # 2. Score controlled derivatives once
    num_scenarios = [s for s in scenarios if s.scenario_type in NUMERICAL_ANOMALY_TYPES]
    qual_scenarios = [
        s
        for s in scenarios
        if not s.unsupported_input_only and s.scenario_type not in NUMERICAL_ANOMALY_TYPES
    ]
    unsup_scenarios = [s for s in scenarios if s.unsupported_input_only]

    num_outputs = [(s, detector.score_sequence(s.sequence)) for s in num_scenarios]
    qual_outputs = [(s, detector.score_sequence(s.sequence)) for s in qual_scenarios]
    unsup_outputs = [(s, detector.score_sequence(s.sequence)) for s in unsup_scenarios]

    # Concatenate numerical scenario arrays for point-level threshold sweep
    y_true_num = np.concatenate([s.is_numerical_anomaly for s, _ in num_outputs])
    scores_num = np.concatenate([out.combined_score for _, out in num_outputs])
    avail_num = np.concatenate([out.score_available for _, out in num_outputs])

    sweep_rows: list[dict[str, Any]] = []
    for thr in thresholds:
        pm = compute_point_metrics(
            y_true=y_true_num, scores=scores_num, score_available=avail_num, threshold=thr
        )

        # Event-level across numerical scenarios
        total_inj = total_det = total_miss = total_unmatched = 0
        delays: list[float] = []
        frags: list[float] = []
        for s, out in num_outputs:
            yp = np.zeros(len(out.combined_score), dtype=bool)
            yp[out.score_available] = out.combined_score[out.score_available] >= thr
            ev = evaluate_events(
                y_true=s.is_numerical_anomaly,
                y_pred=yp,
                timestamps_ms=s.sequence.timestamps_ms,
                merge_gap_s=merge_gap_s,
                match_tolerance_s=match_tolerance_s,
                min_duration_s=min_event_duration_s,
            )
            total_inj += ev["injected_events"]
            total_det += ev["detected_events"]
            total_miss += ev["missed_events"]
            total_unmatched += ev["unmatched_detected_events"]
            if ev["mean_detection_delay_s"] is not None:
                delays.append(ev["mean_detection_delay_s"])
            if ev["mean_fragments_per_detected_event"] > 0:
                frags.append(ev["mean_fragments_per_detected_event"])

        # Background flag rate on unmodified original calibration sequences
        orig_flags = 0
        orig_scored = 0
        orig_hours = 0.0
        for out in orig_outputs:
            orig_scored += int(np.sum(out.score_available))
            orig_flags += int(np.sum(out.score_available & (out.combined_score >= thr)))
            orig_hours += (
                max(1.0, (int(out.timestamps_ms[-1]) - int(out.timestamps_ms[0])) / 1000.0) / 3600.0
            )

        sweep_rows.append(
            {
                "threshold": thr,
                "point_precision": pm["precision"],
                "point_recall": pm["recall"],
                "point_f1": pm["f1"],
                "point_fpr": pm["fpr"],
                "pr_auc_on_scored": pm["pr_auc_on_scored"],
                "roc_auc_on_scored": pm["roc_auc_on_scored"],
                "score_availability": pm["score_availability"],
                "injected_events": total_inj,
                "detected_events": total_det,
                "missed_events": total_miss,
                "event_recall": round(total_det / total_inj if total_inj > 0 else 0.0, 6),
                "unmatched_detected_events": total_unmatched,
                "mean_detection_delay_s": (round(float(np.mean(delays)), 3) if delays else None),
                "mean_fragments_per_detected_event": (
                    round(float(np.mean(frags)), 3) if frags else 0.0
                ),
                "background_flag_rate": round(
                    orig_flags / orig_scored if orig_scored > 0 else 0.0, 6
                ),
                "background_flags_per_hour": round(
                    orig_flags / orig_hours if orig_hours > 0 else 0.0, 3
                ),
            }
        )

    return {
        "sweep_rows": sweep_rows,
        "orig_outputs": orig_outputs,
        "num_outputs": num_outputs,
        "qual_outputs": qual_outputs,
        "unsup_outputs": unsup_outputs,
    }


def summarize_at_threshold(
    *,
    eval_bundle: dict[str, Any],
    threshold: float,
    merge_gap_s: int = 5,
    match_tolerance_s: int = 10,
    min_event_duration_s: int = 1,
) -> dict[str, Any]:
    """Produce detailed breakdown by anomaly type, participant, quality artifacts, and HR-only."""
    orig_outputs = eval_bundle["orig_outputs"]
    num_outputs = eval_bundle["num_outputs"]
    qual_outputs = eval_bundle["qual_outputs"]
    unsup_outputs = eval_bundle["unsup_outputs"]

    # By anomaly type
    by_type_raw: dict[str, list[tuple[ControlledAnomalyScenario, Any]]] = defaultdict(list)
    by_pid_raw: dict[str, list[tuple[ControlledAnomalyScenario, Any]]] = defaultdict(list)
    for s, out in num_outputs:
        by_type_raw[s.scenario_type].append((s, out))
        by_pid_raw[s.participant_id].append((s, out))

    by_type: dict[str, Any] = {}
    for stype, pairs in sorted(by_type_raw.items()):
        yt = np.concatenate([s.is_numerical_anomaly for s, _ in pairs])
        sc = np.concatenate([o.combined_score for _, o in pairs])
        av = np.concatenate([o.score_available for _, o in pairs])
        pm = compute_point_metrics(y_true=yt, scores=sc, score_available=av, threshold=threshold)
        det_ev = sum(
            evaluate_events(
                y_true=s.is_numerical_anomaly,
                y_pred=o.score_available & (o.combined_score >= threshold),
                timestamps_ms=s.sequence.timestamps_ms,
                merge_gap_s=merge_gap_s,
                match_tolerance_s=match_tolerance_s,
                min_duration_s=min_event_duration_s,
            )["detected_events"]
            for s, o in pairs
        )
        by_type[stype] = {
            "num_sequences": len(pairs),
            "point_f1": pm["f1"],
            "point_recall": pm["recall"],
            "point_precision": pm["precision"],
            "pr_auc_on_scored": pm["pr_auc_on_scored"],
            "event_recall": round(det_ev / len(pairs), 6),
        }

    by_participant: dict[str, Any] = {}
    for pid, pairs in sorted(by_pid_raw.items()):
        yt = np.concatenate([s.is_numerical_anomaly for s, _ in pairs])
        sc = np.concatenate([o.combined_score for _, o in pairs])
        av = np.concatenate([o.score_available for _, o in pairs])
        pm = compute_point_metrics(y_true=yt, scores=sc, score_available=av, threshold=threshold)
        by_participant[pid] = {
            "num_scenarios": len(pairs),
            "point_f1": pm["f1"],
            "point_recall": pm["recall"],
            "point_precision": pm["precision"],
        }

    # Quality artifact isolation check (flatline, missing_interval, sensor_disconnection)
    qual_total = 0
    qual_scored = 0
    qual_flagged = 0
    for s, out in qual_outputs:
        mask = s.is_quality_artifact
        qual_total += int(np.sum(mask))
        qual_scored += int(np.sum(mask & out.score_available))
        qual_flagged += int(np.sum(mask & out.score_available & (out.combined_score >= threshold)))

    # Unsupported HR-only benchmark
    unsup_scored = sum(int(np.sum(o.score_available)) for _, o in unsup_outputs)
    unsup_flagged = sum(
        int(np.sum(o.score_available & (o.combined_score >= threshold))) for _, o in unsup_outputs
    )

    # Original unmodified calibration sequences per participant
    orig_by_pid: dict[str, dict[str, Any]] = {}
    for out in orig_outputs:
        pid = out.sequence_id
        n_sc = int(np.sum(out.score_available))
        n_fl = int(np.sum(out.score_available & (out.combined_score >= threshold)))
        hrs = max(1.0, (int(out.timestamps_ms[-1]) - int(out.timestamps_ms[0])) / 1000.0) / 3600.0
        orig_by_pid[pid] = {
            "scored_points": n_sc,
            "score_availability": round(n_sc / len(out.timestamps_ms), 6),
            "background_flags": n_fl,
            "background_flags_per_hour": round(n_fl / hrs, 3),
        }

    return {
        "threshold": threshold,
        "by_anomaly_type": by_type,
        "by_participant_derivatives": by_participant,
        "original_unmodified_calibration": orig_by_pid,
        "quality_artifact_isolation": {
            "artifact_points": qual_total,
            "incorrectly_scored_points": qual_scored,
            "incorrectly_flagged_points": qual_flagged,
        },
        "unsupported_hr_only_benchmark": {
            "scored_points": unsup_scored,
            "background_flags": unsup_flagged,
            "note": (
                "HR-only anomalies are excluded from approved inputs and not counted as detectable."
            ),
        },
    }
