"""Controlled numerical anomaly and artifact injection for physiological sequences."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from nasj_ai.wellness.contracts.common import AnomalyCategory, AnomalyLabel, SignalQualityStatus


@dataclass(frozen=True)
class InjectionResult:
    """Result of injecting a controlled anomaly or artifact into a sequence."""

    heart_rate_bpm: np.ndarray
    motion_energy: np.ndarray
    eda_or_gsr: np.ndarray | None
    signal_quality: list[SignalQualityStatus]
    anomaly_label: list[AnomalyLabel]
    anomaly_category: list[AnomalyCategory]
    is_anomaly: np.ndarray
    metadata: dict[str, Any]


INJECTION_TYPES: tuple[AnomalyLabel, ...] = (
    "sudden_change",
    "sustained_change",
    "gradual_drift",
    "isolated_spike",
    "flatline",
    "missing_interval",
    "motion_artifact",
    "sensor_disconnection",
)


def inject_controlled_anomaly(
    *,
    source_sequence_id: str,
    heart_rate_bpm: np.ndarray,
    motion_energy: np.ndarray,
    eda_or_gsr: np.ndarray | None,
    injection_type: AnomalyLabel,
    seed: int,
    start_idx: int | None = None,
    duration_samples: int | None = None,
) -> InjectionResult:
    """Create a derived copy of a sequence with a controlled numerical anomaly or artifact."""
    n = len(heart_rate_bpm)
    if n < 10:
        raise ValueError("Sequence too short for controlled anomaly injection")

    rng = np.random.default_rng(seed)
    hr = heart_rate_bpm.astype(np.float64, copy=True)
    motion = motion_energy.astype(np.float64, copy=True)
    gsr = eda_or_gsr.astype(np.float64, copy=True) if eda_or_gsr is not None else None

    dur = duration_samples if duration_samples is not None else max(3, min(n // 4, 30))
    if injection_type == "isolated_spike":
        dur = min(3, n // 4)
    start = (
        start_idx if start_idx is not None else int(rng.integers(n // 6, max(n // 6 + 1, n - dur)))
    )
    end = min(n, start + dur)

    quality: list[SignalQualityStatus] = ["valid"] * n
    labels: list[AnomalyLabel] = ["normal"] * n
    categories: list[AnomalyCategory] = ["none"] * n
    is_anom = np.zeros(n, dtype=bool)
    params: dict[str, Any] = {}
    affected_channels: list[str] = ["heart_rate_bpm"]

    if injection_type == "sudden_change":
        delta = float(rng.choice([-1.0, 1.0]) * rng.uniform(18.0, 30.0))
        hr[start:end] = np.clip(hr[start:end] + delta, 35.0, 220.0)
        cat: AnomalyCategory = "numerical_anomaly"
        q_status: SignalQualityStatus = "valid"
        anom_flag = True
        params = {"delta_bpm": round(delta, 3)}
    elif injection_type == "sustained_change":
        delta = float(rng.uniform(15.0, 25.0))
        end = n
        hr[start:end] = np.clip(hr[start:end] + delta, 35.0, 220.0)
        cat = "numerical_anomaly"
        q_status = "valid"
        anom_flag = True
        params = {"delta_bpm": round(delta, 3)}
    elif injection_type == "gradual_drift":
        max_drift = float(rng.uniform(15.0, 28.0))
        ramp = np.linspace(0.0, max_drift, end - start)
        hr[start:end] = np.clip(hr[start:end] + ramp, 35.0, 220.0)
        cat = "numerical_anomaly"
        q_status = "valid"
        anom_flag = True
        params = {"max_drift_bpm": round(max_drift, 3)}
    elif injection_type == "isolated_spike":
        spike = float(rng.choice([-1.0, 1.0]) * rng.uniform(35.0, 55.0))
        hr[start:end] = np.clip(hr[start:end] + spike, 35.0, 240.0)
        cat = "numerical_anomaly"
        q_status = "noisy"
        anom_flag = True
        params = {"spike_bpm": round(spike, 3)}
    elif injection_type == "flatline":
        stuck_val = float(hr[start]) if np.isfinite(hr[start]) else 72.0
        hr[start:end] = stuck_val
        cat = "sensor_artifact"
        q_status = "flatline"
        anom_flag = False
        params = {"stuck_value_bpm": round(stuck_val, 3)}
    elif injection_type == "missing_interval":
        hr[start:end] = np.nan
        cat = "missing_data"
        q_status = "missing"
        anom_flag = False
        params = {"missing_samples": end - start}
    elif injection_type == "sensor_disconnection":
        hr[start:end] = np.nan
        motion[start:end] = np.nan
        if gsr is not None:
            gsr[start:end] = np.nan
            affected_channels.append("eda_or_gsr")
        affected_channels.append("motion_energy")
        cat = "missing_data"
        q_status = "disconnected"
        anom_flag = False
        params = {"disconnected_samples": end - start}
    elif injection_type == "motion_artifact":
        motion_burst = float(rng.uniform(0.35, 0.85))
        motion[start:end] = motion[start:end] + motion_burst
        hr[start:end] = np.clip(
            hr[start:end] + rng.normal(0.0, 12.0, size=end - start), 35.0, 220.0
        )
        affected_channels.append("motion_energy")
        cat = "sensor_artifact"
        q_status = "motion_artifact"
        anom_flag = False
        params = {"motion_burst_g": round(motion_burst, 3)}
    else:
        raise ValueError(f"Unsupported injection_type: {injection_type}")

    for idx in range(start, end):
        quality[idx] = q_status
        labels[idx] = injection_type
        categories[idx] = cat
        is_anom[idx] = anom_flag

    return InjectionResult(
        heart_rate_bpm=hr,
        motion_energy=motion,
        eda_or_gsr=gsr,
        signal_quality=quality,
        anomaly_label=labels,
        anomaly_category=categories,
        is_anomaly=is_anom,
        metadata={
            "source_sequence_id": source_sequence_id,
            "injection_type": injection_type,
            "injection_start_idx": start,
            "injection_end_idx": end,
            "affected_channels": affected_channels,
            "injection_params": params,
            "seed": seed,
            "is_synthetic_modification": True,
        },
    )
