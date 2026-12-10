"""Reproducible synthetic physiological time-series generator for CI and baseline tests."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from nasj_ai.wellness.contracts.common import AnomalyLabel
from nasj_ai.wellness.datasets.generators.anomalies import inject_controlled_anomaly


def generate_synthetic_physiological_session(
    *,
    participant_id: str,
    session_id: str,
    duration_s: float = 60.0,
    sampling_frequency_hz: float = 1.0,
    seed: int = 42,
    include_gsr: bool = False,
    anomaly_type: AnomalyLabel = "normal",
    scenario_id: str = "normal_variation",
    generator_version: str = "0.1.0",
) -> list[dict[str, Any]]:
    """Generate deterministic synthetic physiological samples conforming to PhysiologicalSample."""
    rng = np.random.default_rng(seed)
    n_samples = max(10, int(round(duration_s * sampling_frequency_hz)))
    t = np.arange(n_samples, dtype=np.float64) / sampling_frequency_hz
    ts_ms = np.round(t * 1000.0).astype(np.int64)

    baseline_hr = float(rng.uniform(62.0, 84.0))
    hr = baseline_hr + 4.0 * np.sin(2.0 * math.pi * t / 30.0) + rng.normal(0.0, 1.2, size=n_samples)
    hr = np.clip(hr, 45.0, 180.0)
    motion = np.clip(
        0.05
        + 0.03 * np.abs(np.sin(2.0 * math.pi * t / 12.0))
        + rng.normal(0.0, 0.01, size=n_samples),
        0.0,
        2.0,
    )
    gsr = (
        np.clip(
            0.5 + 0.08 * np.sin(2.0 * math.pi * t / 45.0) + rng.normal(0.0, 0.01, size=n_samples),
            0.05,
            2.0,
        )
        if include_gsr
        else None
    )

    if anomaly_type != "normal":
        injected = inject_controlled_anomaly(
            source_sequence_id=session_id,
            heart_rate_bpm=hr,
            motion_energy=motion,
            eda_or_gsr=gsr,
            injection_type=anomaly_type,
            seed=seed + 1000,
        )
        hr = injected.heart_rate_bpm
        motion = injected.motion_energy
        gsr = injected.eda_or_gsr
        qualities = injected.signal_quality
        labels = injected.anomaly_label
        categories = injected.anomaly_category
        is_anom = injected.is_anomaly
    else:
        qualities = ["valid"] * n_samples
        labels = ["normal"] * n_samples
        categories = ["none"] * n_samples
        is_anom = np.zeros(n_samples, dtype=bool)

    rows: list[dict[str, Any]] = []
    for idx in range(n_samples):
        hr_val = None if not np.isfinite(hr[idx]) else float(hr[idx])
        mot_val = None if not np.isfinite(motion[idx]) else float(motion[idx])
        gsr_val = None if gsr is None or not np.isfinite(gsr[idx]) else float(gsr[idx])
        rows.append(
            {
                "schema_version": "1.0.0",
                "participant_id": participant_id,
                "session_id": session_id,
                "sample_index": idx,
                "timestamp_ms": int(ts_ms[idx]),
                "sampling_frequency_hz": float(sampling_frequency_hz),
                "heart_rate_bpm": hr_val,
                "motion_energy": mot_val,
                "gsr_raw": gsr_val,
                "signal_quality": qualities[idx],
                "hr_available": hr_val is not None,
                "motion_available": mot_val is not None,
                "gsr_available": gsr_val is not None,
                "scenario_id": scenario_id,
                "anomaly_label": labels[idx],
                "anomaly_category": categories[idx],
                "is_anomaly": bool(is_anom[idx]),
                "data_provenance": "synthetic",
                "generator_version": generator_version,
            }
        )
    return rows
