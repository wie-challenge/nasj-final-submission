"""Verified WISDM activity dataset loader with strict split and feature separation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import pyarrow.parquet as pq

from nasj_ai.mlops.lineage import DatasetLineageRecord, verify_and_build_lineage
from nasj_ai.wellness.contracts.imu import MOTION_WINDOW_ARROW_SCHEMA, MOTION_WINDOW_COLUMNS

CHANNEL_ORDER: tuple[str, ...] = (
    "accel_x_g",
    "accel_y_g",
    "accel_z_g",
    "gyro_x_dps",
    "gyro_y_dps",
    "gyro_z_dps",
)


@dataclass(frozen=True)
class LoadedActivitySplit:
    """In-memory representation of one verified activity split with metadata separated."""

    split_name: str
    windows: np.ndarray  # shape: (N, window_length, 6), float64
    labels: list[str]
    original_labels: list[str]
    participant_ids: list[str]
    window_ids: list[str]
    valid_mask: np.ndarray  # shape: (N,), bool
    lineage: DatasetLineageRecord


def load_activity_split(
    dataset_dir: Path,
    split: Literal["train", "validation", "test"],
    *,
    expected_window_length: int = 40,
    allow_test: bool = False,
) -> LoadedActivitySplit:
    """Load a verified activity dataset split, blocking test access during development."""
    if split == "test" and not allow_test:
        raise PermissionError(
            "Loading the held-out 'test' split is blocked during model development"
        )

    lineage = verify_and_build_lineage(
        dataset_dir,
        selected_features=list(CHANNEL_ORDER),
        label_taxonomy="development_proxy_4class",
        qualification_status="qualified_for_prototype",
    )

    parquet_path = dataset_dir / f"{split}.parquet"
    if not parquet_path.exists():
        raise FileNotFoundError(f"Missing split file: {parquet_path}")

    table = pq.read_table(parquet_path)
    if tuple(table.column_names) != MOTION_WINDOW_COLUMNS:
        raise ValueError("Unexpected columns in motion window Parquet file")
    if not table.schema.equals(MOTION_WINDOW_ARROW_SCHEMA, check_metadata=False):
        raise ValueError("Arrow schema mismatch against MOTION_WINDOW_ARROW_SCHEMA")

    n_rows = table.num_rows
    if n_rows == 0:
        raise ValueError(f"Split '{split}' is empty")

    # Check gyro availability
    for col in CHANNEL_ORDER:
        if table[col].null_count > 0:
            raise ValueError(f"Missing channel values in '{col}' for 6-axis loader")

    windows = np.empty((n_rows, expected_window_length, 6), dtype=np.float64)
    valid_mask = np.ones(n_rows, dtype=bool)

    for c_idx, col in enumerate(CHANNEL_ORDER):
        col_lists = table[col].to_pylist()
        for r_idx, seq in enumerate(col_lists):
            if len(seq) != expected_window_length:
                raise ValueError(
                    f"Window {r_idx} in '{col}' has length {len(seq)} != {expected_window_length}"
                )
            arr = np.asarray(seq, dtype=np.float64)
            if not np.all(np.isfinite(arr)):
                valid_mask[r_idx] = False
            windows[r_idx, :, c_idx] = arr

    return LoadedActivitySplit(
        split_name=split,
        windows=windows,
        labels=table["mapped_activity_label"].to_pylist(),
        original_labels=table["original_activity_label"].to_pylist(),
        participant_ids=table["participant_id"].to_pylist(),
        window_ids=table["window_id"].to_pylist(),
        valid_mask=valid_mask,
        lineage=lineage,
    )
