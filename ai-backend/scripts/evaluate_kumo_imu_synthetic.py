"""Run an engineering-only synthetic IMU comparison; never qualifies deployment."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import numpy as np

from nasj_ai.wellness.anomaly.events import evaluate_events
from nasj_ai.wellness.anomaly.imu_baselines import (
    BaselineScores,
    ewma_residual,
    robust_multivariate_distance,
    rolling_mad,
    rolling_zscore,
)
from nasj_ai.wellness.anomaly.imu_features import extract_imu_feature_window
from nasj_ai.wellness.datasets.generators.imu_anomalies import (
    inject_motion_anomaly,
    inject_sensor_fault,
)

ROOT = Path(__file__).resolve().parents[1]
CHECKPOINT = ROOT / "models/artifacts/wellness/anomaly/kumo/pretrained/upstream_5724bc9d0459"
PYTHON = ROOT / "research/kumo/.venv/bin/python"
WORKER = ROOT / "research/kumo/runner/kumo_worker.py"
FEATURES = (
    "accel_magnitude_mean_g",
    "accel_magnitude_std_g",
    "accel_magnitude_rms_g",
    "accel_rms_deviation_g",
    "gyro_magnitude_mean_dps",
    "gyro_magnitude_std_dps",
    "gyro_magnitude_rms_dps",
    "accel_jerk_rms_g_per_s",
    "gyro_jerk_rms_dps_per_s",
    "signal_magnitude_area_g",
    "active_sample_fraction",
    "motion_energy_g2",
)


def _kumo_scores(values: np.ndarray) -> dict[str, Any]:
    payload = {
        "model_path": str(CHECKPOINT / "final_model.pth"),
        "model_config_path": str(CHECKPOINT / "curriculum_medium.yaml"),
        "seed": 42,
        "nsample": 1,
        "threshold_strategy": "scs",
        "feature_names": list(FEATURES),
        "segments": [values.tolist()],
    }
    clean_env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "OMP_NUM_THREADS": "8",
        "MKL_NUM_THREADS": "8",
    }
    proc = subprocess.run(
        [str(PYTHON), str(WORKER)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        env=clean_env,
        check=True,
    )
    result = json.loads(proc.stdout)
    return {
        "scores": np.asarray(result["segments"][0]["mae"], dtype=np.float64),
        "elapsed_s": float(result["total_elapsed_s"]),
        "peak_rss_bytes": int(result["peak_rss_bytes"]),
    }


def _generate_features(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    features = np.empty((n, len(FEATURES)), dtype=np.float64)
    for window in range(n):
        hz = 20.0
        local_t = np.arange(40, dtype=np.float64) / hz + window * 2.0
        amp = 0.025 + 0.01 * np.sin(window / 19.0) + rng.normal(0, 0.002)
        phase = rng.uniform(0, 2 * np.pi)
        samples = np.column_stack(
            (
                amp * np.sin(2 * np.pi * 1.4 * local_t + phase),
                amp * 0.7 * np.cos(2 * np.pi * 1.4 * local_t + phase),
                1.0 + amp * 0.35 * np.sin(2 * np.pi * 2.8 * local_t + phase),
                24.0 * amp * np.cos(2 * np.pi * 1.4 * local_t + phase),
                18.0 * amp * np.sin(2 * np.pi * 1.4 * local_t + phase),
                0.5 * np.sin(2 * np.pi * 0.7 * local_t + phase),
            )
        )
        samples[:, :3] += rng.normal(0, 0.003, size=(40, 3))
        samples[:, 3:] += rng.normal(0, 0.15, size=(40, 3))
        timestamps = window * 2000 + np.arange(40, dtype=np.int64) * 50
        features[window] = extract_imu_feature_window(
            samples, timestamps, sampling_frequency_hz=hz
        ).values
    return features


def run() -> dict[str, Any]:
    n = 400
    reference = _generate_features(100, seed=20261207)
    evaluation = _generate_features(n, seed=20261208)
    labels = np.zeros(n, dtype=bool)
    scenarios: tuple[
        tuple[
            Literal["abrupt_change", "sustained_change", "repetitive_pattern", "gradual_drift"], int
        ],
        ...,
    ] = (
        ("abrupt_change", 100),
        ("sustained_change", 180),
        ("repetitive_pattern", 260),
        ("gradual_drift", 340),
    )
    for scenario_kind, start in scenarios:
        injected = inject_motion_anomaly(
            evaluation, kind=scenario_kind, start_index=start, duration=20, seed=1000 + start
        )
        evaluation = injected.values
        labels |= injected.anomaly_mask

    fault_checks: dict[str, Any] = {}
    fault_kinds: tuple[
        Literal["missing_interval", "flatline", "saturation", "disconnection"], ...
    ] = (
        "missing_interval",
        "flatline",
        "saturation",
        "disconnection",
    )
    for fault_kind in fault_kinds:
        fault = inject_sensor_fault(evaluation, kind=fault_kind, start_index=30, duration=10)
        fault_checks[fault_kind] = {
            "affected_rows": int(np.sum(fault.fault_mask)),
            "valid_rows_in_fault_interval": int(np.sum(fault.valid_mask & fault.fault_mask)),
            "nonfinite_values_in_fault_interval": int(
                np.sum(~np.isfinite(fault.values[fault.fault_mask]))
            ),
            "counted_as_behavioral_anomaly": False,
        }

    timestamps = np.arange(n, dtype=np.int64) * 2000
    reports: dict[str, Any] = {
        "status": "synthetic_engineering_only_not_qualification",
        "dataset": "seeded_synthetic_imu_features_v1",
        "reference_seed": 20261207,
        "evaluation_seed": 20261208,
        "split_policy": "independent_seeds_nonoverlapping_sessions_not_participant_disjoint",
        "raw_signal_source": (
            "seeded six-axis windows passed through the v1.0.0 IMU feature extractor"
        ),
        "injections_applied_to": "derived feature-series after extraction; engineering labels only",
        "reference_rows": len(reference),
        "evaluation_rows": len(evaluation),
        "cadence_ms": 2000,
        "scenarios": [kind for kind, _ in scenarios],
        "sensor_quality_fault_checks": fault_checks,
        "sensor_faults_scored_as_behavioral_anomalies": False,
        "activity_labels_used_as_anomaly_labels": False,
        "threshold_policy": (
            "99th percentile of each detector's scores on the same unmodified reference segment"
        ),
        "comparisons": {},
    }

    baseline_factories: dict[str, Callable[[np.ndarray], BaselineScores]] = {
        "rolling_zscore": rolling_zscore,
        "rolling_mad": rolling_mad,
        "ewma": ewma_residual,
        "robust_multivariate_distance": robust_multivariate_distance,
    }
    for name, scorer in baseline_factories.items():
        ref = scorer(reference)
        ev = scorer(evaluation)
        threshold = float(np.quantile(ref.scores[ref.available], 0.99))
        pred = ev.available & (ev.scores >= threshold)
        reports["comparisons"][name] = {
            "threshold": threshold,
            "point_metrics": _point_metrics(labels, ev.scores, ev.available, threshold),
            "event_metrics": evaluate_events(
                y_true=labels,
                y_pred=pred,
                timestamps_ms=timestamps,
                merge_gap_s=5,
                match_tolerance_s=10,
                min_duration_s=2,
            ),
            "reference_score_availability": float(np.mean(ref.available)),
            "evaluation_score_availability": float(np.mean(ev.available)),
        }

    t0 = time.perf_counter()
    kumo_ref = _kumo_scores(reference)
    kumo_eval = _kumo_scores(evaluation)
    kumo_threshold = float(np.quantile(kumo_ref["scores"], 0.99))
    kumo_pred = kumo_eval["scores"] >= kumo_threshold
    reports["comparisons"]["kumo_retrospective_batch"] = {
        "threshold": kumo_threshold,
        "point_metrics": _point_metrics(
            labels, kumo_eval["scores"], np.ones(n, dtype=bool), kumo_threshold
        ),
        "event_metrics": evaluate_events(
            y_true=labels,
            y_pred=kumo_pred,
            timestamps_ms=timestamps,
            merge_gap_s=5,
            match_tolerance_s=10,
            min_duration_s=2,
        ),
        "reference_score_availability": 1.0,
        "evaluation_score_availability": 1.0,
        "reference_worker_elapsed_s": kumo_ref["elapsed_s"],
        "evaluation_worker_elapsed_s": kumo_eval["elapsed_s"],
        "peak_rss_bytes": max(kumo_ref["peak_rss_bytes"], kumo_eval["peak_rss_bytes"]),
        "script_wall_s": round(time.perf_counter() - t0, 4),
    }
    return reports


def _point_metrics(
    y_true: np.ndarray, scores: np.ndarray, available: np.ndarray, threshold: float
) -> dict[str, float | int]:
    y_pred = available & (scores >= threshold)
    tp = int(np.sum(y_true & y_pred))
    fp = int(np.sum(~y_true & y_pred))
    fn = int(np.sum(y_true & ~y_pred))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "score_availability": float(np.mean(available)),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "models/artifacts/wellness/anomaly/kumo_imu_phase2/synthetic_comparison.json",
    )
    args = parser.parse_args()
    report = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
