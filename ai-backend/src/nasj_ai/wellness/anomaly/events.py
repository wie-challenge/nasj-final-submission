"""Reusable event-level anomaly evaluation with merging, tolerance matching, and delay."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class TimeInterval:
    """Closed-index interval [start_idx, end_idx] with timestamps in ms."""

    start_idx: int
    end_idx: int
    start_ms: int
    end_ms: int


def extract_merged_events(
    mask: np.ndarray,
    timestamps_ms: np.ndarray,
    *,
    merge_gap_s: int = 5,
    min_duration_s: int = 1,
) -> list[TimeInterval]:
    """Extract contiguous True intervals, merging gaps <= merge_gap_s."""
    if len(mask) == 0:
        return []
    raw: list[tuple[int, int]] = []
    in_evt = False
    start = 0
    for i, val in enumerate(mask):
        if val and not in_evt:
            in_evt = True
            start = i
        elif not val and in_evt:
            in_evt = False
            raw.append((start, i - 1))
    if in_evt:
        raw.append((start, len(mask) - 1))

    if not raw:
        return []

    merged: list[tuple[int, int]] = [raw[0]]
    merge_gap_ms = merge_gap_s * 1000
    for s, e in raw[1:]:
        ps, pe = merged[-1]
        if int(timestamps_ms[s] - timestamps_ms[pe]) <= merge_gap_ms:
            merged[-1] = (ps, e)
        else:
            merged.append((s, e))

    out: list[TimeInterval] = []
    min_dur_ms = (min_duration_s - 1) * 1000
    for s, e in merged:
        if int(timestamps_ms[e] - timestamps_ms[s]) >= min_dur_ms:
            out.append(
                TimeInterval(
                    start_idx=s,
                    end_idx=e,
                    start_ms=int(timestamps_ms[s]),
                    end_ms=int(timestamps_ms[e]),
                )
            )
    return out


def evaluate_events(
    *,
    y_true: np.ndarray,
    y_pred: np.ndarray,
    timestamps_ms: np.ndarray,
    merge_gap_s: int = 5,
    match_tolerance_s: int = 10,
    min_duration_s: int = 1,
) -> dict[str, Any]:
    """Match ground-truth events to predicted events one-to-one with tolerance."""
    gt_events = extract_merged_events(
        y_true, timestamps_ms, merge_gap_s=merge_gap_s, min_duration_s=min_duration_s
    )
    pred_events = extract_merged_events(
        y_pred, timestamps_ms, merge_gap_s=merge_gap_s, min_duration_s=min_duration_s
    )

    tol_ms = match_tolerance_s * 1000
    matched_gt: set[int] = set()
    matched_pred: set[int] = set()
    delays_s: list[float] = []
    fragments_per_gt: list[int] = []

    for gi, ge in enumerate(gt_events):
        overlapping_preds: list[int] = []
        for pi, pe in enumerate(pred_events):
            if pe.end_ms >= ge.start_ms - tol_ms and pe.start_ms <= ge.end_ms + tol_ms:
                overlapping_preds.append(pi)
        if overlapping_preds:
            matched_gt.add(gi)
            for pi in overlapping_preds:
                matched_pred.add(pi)
            first_pe = pred_events[overlapping_preds[0]]
            delay = max(0.0, (first_pe.start_ms - ge.start_ms) / 1000.0)
            delays_s.append(delay)
            fragments_per_gt.append(len(overlapping_preds))

    n_gt = len(gt_events)
    n_pred = len(pred_events)
    n_det = len(matched_gt)
    n_miss = n_gt - n_det
    unmatched_pred = n_pred - len(matched_pred)
    event_recall = n_det / n_gt if n_gt > 0 else 0.0

    monitored_hours = (
        max(1.0, (int(timestamps_ms[-1]) - int(timestamps_ms[0])) / 1000.0) / 3600.0
        if len(timestamps_ms) > 1
        else 1.0 / 3600.0
    )

    return {
        "injected_events": n_gt,
        "detected_events": n_det,
        "missed_events": n_miss,
        "event_recall": round(event_recall, 6),
        "predicted_events": n_pred,
        "unmatched_detected_events": unmatched_pred,
        "mean_detection_delay_s": round(float(np.mean(delays_s)), 3) if delays_s else None,
        "median_detection_delay_s": round(float(np.median(delays_s)), 3) if delays_s else None,
        "mean_fragments_per_detected_event": (
            round(float(np.mean(fragments_per_gt)), 3) if fragments_per_gt else 0.0
        ),
        "unmatched_events_per_hour": round(unmatched_pred / monitored_hours, 3),
    }
