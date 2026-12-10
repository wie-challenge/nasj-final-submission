"""Deterministic engineering-only motion anomaly and sensor-fault injection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

MotionAnomaly = Literal["abrupt_change", "sustained_change", "repetitive_pattern", "gradual_drift"]
SensorFault = Literal["missing_interval", "flatline", "saturation", "disconnection"]


@dataclass(frozen=True)
class InjectedMotionSeries:
    values: np.ndarray
    anomaly_mask: np.ndarray
    start_index: int
    end_index: int
    kind: MotionAnomaly
    provenance: str = "synthetic_engineering_only"


@dataclass(frozen=True)
class InjectedSensorFault:
    values: np.ndarray
    valid_mask: np.ndarray
    fault_mask: np.ndarray
    kind: SensorFault


def inject_motion_anomaly(
    values: np.ndarray, *, kind: MotionAnomaly, start_index: int, duration: int, seed: int = 42
) -> InjectedMotionSeries:
    x = np.asarray(values, dtype=np.float64).copy()
    if x.ndim != 2 or x.shape[1] < 4 or duration < 1 or start_index < 0 or start_index >= len(x):
        raise ValueError("expected (T,C>=4) values and a valid nonempty injection interval")
    end = min(len(x), start_index + duration)
    rng = np.random.default_rng(seed)
    before = x[max(0, start_index - max(10, duration)) : start_index]
    scale = (
        np.maximum(np.std(before, axis=0), np.maximum(np.abs(np.mean(before, axis=0)) * 0.1, 1e-3))
        if len(before)
        else np.maximum(np.std(x, axis=0), 1e-3)
    )
    target = x[start_index:end]
    if kind == "abrupt_change":
        target += rng.choice((-1.0, 1.0), size=x.shape[1]) * 4.0 * scale
    elif kind == "sustained_change":
        target += 3.0 * scale
    elif kind == "gradual_drift":
        target += np.linspace(0.0, 4.0, len(target))[:, None] * scale
    elif kind == "repetitive_pattern":
        phase = np.arange(len(target), dtype=np.float64)[:, None]
        target[:] = np.mean(before, axis=0) + 2.0 * scale * np.sin(2 * np.pi * phase / 4.0)
    else:
        raise ValueError(f"unsupported motion anomaly: {kind}")
    x[start_index:end] = target
    mask = np.zeros(len(x), dtype=bool)
    mask[start_index:end] = True
    return InjectedMotionSeries(x, mask, start_index, end, kind)


def inject_sensor_fault(
    values: np.ndarray, *, kind: SensorFault, start_index: int, duration: int
) -> InjectedSensorFault:
    x = np.asarray(values, dtype=np.float64).copy()
    if x.ndim != 2 or duration < 1 or start_index < 0 or start_index >= len(x):
        raise ValueError("expected (T,C) values and a valid nonempty fault interval")
    end = min(len(x), start_index + duration)
    fault = np.zeros(len(x), dtype=bool)
    fault[start_index:end] = True
    valid = np.ones(len(x), dtype=bool)
    if kind in ("missing_interval", "disconnection"):
        x[start_index:end] = np.nan
        valid[start_index:end] = False
    elif kind == "flatline":
        if start_index == 0:
            x[start_index:end] = x[end - 1]
        else:
            x[start_index:end] = x[start_index - 1]
    elif kind == "saturation":
        x[start_index:end] = np.sign(x[start_index:end] + 1e-12) * 1e6
        valid[start_index:end] = False
    else:
        raise ValueError(f"unsupported sensor fault: {kind}")
    return InjectedSensorFault(x, valid, fault, kind)
