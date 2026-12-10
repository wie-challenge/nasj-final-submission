#!/usr/bin/env python3
"""Measure causal lightweight-baseline metrics and compute in isolated child processes."""

from __future__ import annotations

import argparse
import json
import resource
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from evaluate_kumo_imu_synthetic import _generate_features

from nasj_ai.wellness.anomaly.events import evaluate_events
from nasj_ai.wellness.anomaly.imu_baselines import (
    ewma_residual,
    robust_multivariate_distance,
    rolling_mad,
    rolling_zscore,
)

SCORERS: dict[str, Any] = {
    "rolling_zscore": rolling_zscore,
    "rolling_mad": rolling_mad,
    "ewma": ewma_residual,
    "robust_multivariate_distance": robust_multivariate_distance,
}
ARCHIVE = Path(
    "models/artifacts/wellness/anomaly/kumo_imu_phase2/phase2b-diagnostics/phase2b-diagnostic-arrays.npz"
)


def _one(name: str, archive: Path) -> dict[str, Any]:
    with np.load(archive) as arrays:
        evaluation = arrays["evaluation_features"]
        labels = arrays["anomaly_labels"]
    reference = _generate_features(100, seed=20261207)
    cpu_start = time.process_time()
    wall_start = time.perf_counter()
    scorer = SCORERS[name]
    reference_scores = scorer(reference)
    evaluation_scores = scorer(evaluation)
    threshold = float(np.quantile(reference_scores.scores[reference_scores.available], 0.99))
    prediction = evaluation_scores.available & (evaluation_scores.scores >= threshold)
    cpu_s = time.process_time() - cpu_start
    wall_s = time.perf_counter() - wall_start
    peak_rss_bytes = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024)

    point_tp = int(np.sum(labels & prediction))
    point_fp = int(np.sum(~labels & prediction))
    point_fn = int(np.sum(labels & ~prediction))
    precision = point_tp / (point_tp + point_fp) if point_tp + point_fp else 0.0
    recall = point_tp / (point_tp + point_fn) if point_tp + point_fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    event = evaluate_events(
        y_true=labels,
        y_pred=prediction,
        timestamps_ms=np.arange(len(labels), dtype=np.int64) * 2000,
        merge_gap_s=5,
        match_tolerance_s=10,
        min_duration_s=2,
    )
    duration_hours = len(labels) * 2 / 3600
    return {
        "threshold": threshold,
        "tp": point_tp,
        "fp": point_fp,
        "fn": point_fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "event_recall": event["event_recall"],
        "median_detection_delay_s": event["median_detection_delay_s"],
        "false_alerts_per_observation_hour": point_fp / duration_hours,
        "score_availability": float(evaluation_scores.available.mean()),
        "reference_score_availability": float(reference_scores.available.mean()),
        "wall_seconds_scoring_reference_and_evaluation": wall_s,
        "cpu_seconds_scoring_reference_and_evaluation": cpu_s,
        "throughput_evaluation_rows_per_second": len(evaluation) / wall_s,
        "process_peak_rss_bytes": peak_rss_bytes,
        "execution_mode": "causal_online",
        "threshold_policy": "detector-specific 99th percentile on same 100-row reference fixture",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--detector", choices=tuple(SCORERS))
    parser.add_argument("--arrays", type=Path, default=ARCHIVE)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.detector:
        print(json.dumps(_one(args.detector, args.arrays), sort_keys=True))
        return 0
    results = {}
    for detector in SCORERS:
        child = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--detector",
                detector,
                "--arrays",
                str(args.arrays.resolve()),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        results[detector] = json.loads(child.stdout)
    report = {
        "schema_version": "nasj.kumo-baseline-compute-profile/1",
        "status": "synthetic_engineering_only_not_qualification",
        "same_fixture_as": "synthetic-comparison.json",
        "isolated_child_process_per_detector": True,
        "comparisons": results,
    }
    output = args.output or Path("docs/evidence/kumo-phase2b/baseline-compute-profile.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"detectors": len(results), "output": str(output)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
