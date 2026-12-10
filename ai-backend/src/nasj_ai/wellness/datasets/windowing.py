"""Deterministic sliding-window generation for motion time series."""

from __future__ import annotations

from typing import Any

import numpy as np

from nasj_ai.wellness.contracts.common import DataProvenance, DevelopmentActivityLabel


def generate_segment_windows(
    *,
    participant_id: str,
    source_segment_id: str,
    timestamps_ms: np.ndarray,
    accel_g: np.ndarray,
    gyro_dps: np.ndarray | None,
    valid_mask: np.ndarray,
    imputed_mask: np.ndarray,
    original_activity_label: str,
    mapped_activity_label: DevelopmentActivityLabel,
    split: str,
    sampling_frequency_hz: float,
    window_duration_s: float,
    window_overlap: float,
    min_valid_coverage: float,
    data_provenance: DataProvenance,
    preprocessing_version: str,
    window_index_offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Slice a single continuous activity segment into fixed-length overlapping windows."""
    window_size = int(round(sampling_frequency_hz * window_duration_s))
    stride = max(1, int(round(window_size * (1.0 - window_overlap))))
    n_samples = len(timestamps_ms)
    if n_samples < window_size:
        return [], 0

    channels_available = ["accel_x_g", "accel_y_g", "accel_z_g"]
    if gyro_dps is not None:
        channels_available.extend(["gyro_x_dps", "gyro_y_dps", "gyro_z_dps"])

    windows: list[dict[str, Any]] = []
    discarded = 0
    step_ms = int(round(1000.0 / sampling_frequency_hz))

    for start in range(0, n_samples - window_size + 1, stride):
        end = start + window_size
        valid_ratio = float(np.mean(valid_mask[start:end]))
        if valid_ratio < min_valid_coverage:
            discarded += 1
            continue

        ax = accel_g[start:end, 0]
        ay = accel_g[start:end, 1]
        az = accel_g[start:end, 2]
        if not (np.all(np.isfinite(ax)) and np.all(np.isfinite(ay)) and np.all(np.isfinite(az))):
            discarded += 1
            continue

        gx: np.ndarray | None = None
        gy: np.ndarray | None = None
        gz: np.ndarray | None = None
        if gyro_dps is not None:
            gx = gyro_dps[start:end, 0]
            gy = gyro_dps[start:end, 1]
            gz = gyro_dps[start:end, 2]
            if not (
                np.all(np.isfinite(gx)) and np.all(np.isfinite(gy)) and np.all(np.isfinite(gz))
            ):
                discarded += 1
                continue

        imputed_ratio = float(np.mean(imputed_mask[start:end]))
        quality = "noisy" if imputed_ratio > 0.0 else "valid"
        win_num = window_index_offset + len(windows)
        windows.append(
            {
                "schema_version": "1.0.0",
                "window_id": f"{participant_id}_{source_segment_id}_w{win_num:05d}",
                "participant_id": participant_id,
                "source_segment_id": source_segment_id,
                "start_timestamp_ms": int(timestamps_ms[start]),
                "end_timestamp_ms": int(timestamps_ms[end - 1]) + step_ms,
                "sampling_frequency_hz": float(sampling_frequency_hz),
                "original_activity_label": original_activity_label,
                "mapped_activity_label": mapped_activity_label,
                "channels_available": channels_available,
                "valid_sample_ratio": valid_ratio,
                "imputed_sample_ratio": imputed_ratio,
                "signal_quality": quality,
                "split": split,
                "data_provenance": data_provenance,
                "preprocessing_version": preprocessing_version,
                "accel_x_g": [float(v) for v in ax],
                "accel_y_g": [float(v) for v in ay],
                "accel_z_g": [float(v) for v in az],
                "gyro_x_dps": [float(v) for v in gx] if gx is not None else None,
                "gyro_y_dps": [float(v) for v in gy] if gy is not None else None,
                "gyro_z_dps": [float(v) for v in gz] if gz is not None else None,
            }
        )

    return windows, discarded
