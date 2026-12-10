"""Shared validation routines for Wellness AI Parquet datasets and releases."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyarrow as pa

from nasj_ai.wellness.contracts.common import SUPPORTED_DEVELOPMENT_LABELS
from nasj_ai.wellness.contracts.imu import MOTION_WINDOW_ARROW_SCHEMA, MOTION_WINDOW_COLUMNS
from nasj_ai.wellness.contracts.manifest import DatasetManifest
from nasj_ai.wellness.datasets.splitting import verify_participant_isolation
from nasj_ai.wellness.datasets.storage import read_parquet, verify_release


def validate_motion_window_table(
    table: pa.Table,
    *,
    expected_split: str | None = None,
    expected_provenance: str | None = None,
) -> dict[str, int]:
    """Validate a motion-window Parquet table against contract, finiteness, and label rules."""
    if tuple(table.column_names) != MOTION_WINDOW_COLUMNS:
        raise ValueError(
            f"Column mismatch: expected {MOTION_WINDOW_COLUMNS}, got {tuple(table.column_names)}"
        )
    if not table.schema.equals(MOTION_WINDOW_ARROW_SCHEMA, check_metadata=False):
        raise ValueError("Arrow schema mismatch against MOTION_WINDOW_ARROW_SCHEMA")

    if table.num_rows == 0:
        raise ValueError("Motion window table is empty")

    splits = set(table["split"].to_pylist())
    if expected_split is not None and splits != {expected_split}:
        raise ValueError(f"Expected split '{expected_split}', found {splits}")

    provenances = set(table["data_provenance"].to_pylist())
    if expected_provenance is not None and provenances != {expected_provenance}:
        raise ValueError(f"Expected provenance '{expected_provenance}', found {provenances}")

    mapped_labels = set(table["mapped_activity_label"].to_pylist())
    invalid_labels = mapped_labels - set(SUPPORTED_DEVELOPMENT_LABELS)
    if invalid_labels:
        raise ValueError(f"Unsupported mapped_activity_label values: {invalid_labels}")

    start_ts = table["start_timestamp_ms"].to_numpy()
    end_ts = table["end_timestamp_ms"].to_numpy()
    if np.any(start_ts < 0) or np.any(end_ts <= start_ts):
        raise ValueError("Invalid window timestamps detected")

    window_ids = table["window_id"].to_pylist()
    if len(set(window_ids)) != len(window_ids):
        raise ValueError("Duplicate window_id values detected")

    for col in ("accel_x_g", "accel_y_g", "accel_z_g"):
        for seq in table[col].to_pylist():
            arr = np.asarray(seq, dtype=np.float64)
            if not np.all(np.isfinite(arr)):
                raise ValueError(f"Nonfinite values detected in {col}")

    label_counts: dict[str, int] = {}
    for lbl in table["mapped_activity_label"].to_pylist():
        label_counts[lbl] = label_counts.get(lbl, 0) + 1
    return label_counts


def validate_activity_release(release_dir: Path) -> DatasetManifest:
    """Validate an entire activity dataset release (manifest, checksums, splits, isolation)."""
    manifest = verify_release(release_dir)
    split_participants_map: dict[str, list[str]] = {}

    for split_name, split_meta in manifest.splits.items():
        table = read_parquet(release_dir / split_meta.filename)
        if table.num_rows != split_meta.num_records:
            raise ValueError(
                f"Record count mismatch in {split_meta.filename}: "
                f"expected {split_meta.num_records}, got {table.num_rows}"
            )
        validate_motion_window_table(
            table,
            expected_split=split_name,
            expected_provenance=manifest.data_origin,
        )
        pids = sorted(set(table["participant_id"].to_pylist()))
        if pids != sorted(split_meta.participant_ids):
            raise ValueError(f"Participant mismatch in {split_meta.filename}")
        split_participants_map[split_name] = pids

    verify_participant_isolation(split_participants_map)
    return manifest
