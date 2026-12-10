"""Reusable physiological time-series loader with evaluation-split protection."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import pyarrow.parquet as pq

from nasj_ai.mlops.lineage import DatasetLineageRecord, verify_and_build_lineage

APPROVED_FEATURE_COLUMNS: tuple[str, ...] = ("motion_energy", "eda_us")

CHANNEL_AVAILABILITY_COLUMNS: dict[str, str] = {
    "motion_energy": "motion_available",
    "eda_us": "eda_available",
}

EXCLUDED_MODEL_COLUMNS: frozenset[str] = frozenset(
    {
        "heart_rate_est_bpm",
        "reference_hr_bpm",
        "ppg_bvp_rms",
        "hr_est_available",
        "participant_id",
        "sequence_id",
        "source_sequence_id",
        "activity_code",
        "anomaly_label",
        "anomaly_category",
        "is_anomaly",
        "is_synthetic_modification",
        "injection_type",
        "injection_seed",
        "split",
    }
)


@dataclass(frozen=True)
class PhysiologicalSequence:
    """Single chronological physiological sequence with separated features and metadata."""

    sequence_id: str
    participant_id: str
    timestamps_ms: np.ndarray  # int64, shape (T,)
    features: np.ndarray  # float64, shape (T, C) matching feature_names
    feature_names: tuple[str, ...]
    channel_available: np.ndarray  # bool, shape (T, C)
    signal_quality: list[str]
    is_synthetic_modification: bool
    sampling_frequency_hz: float


@dataclass(frozen=True)
class LoadedPhysiologicalSplit:
    """Verified physiological split grouped by sequence with lineage metadata."""

    split_name: str
    sequences: list[PhysiologicalSequence]
    feature_names: tuple[str, ...]
    lineage: DatasetLineageRecord


def load_physiological_split(
    dataset_dir: Path,
    split: Literal["reference", "calibration", "evaluation"],
    *,
    feature_allowlist: tuple[str, ...] = APPROVED_FEATURE_COLUMNS,
    allow_evaluation: bool = False,
) -> LoadedPhysiologicalSplit:
    """Load verified PPG-DaLiA split grouped by sequence; blocks 'evaluation' by default."""
    if split == "evaluation" and not allow_evaluation:
        raise PermissionError(
            "Loading the held-out 'evaluation' split is blocked during Phase 4A development"
        )

    bad = set(feature_allowlist) & EXCLUDED_MODEL_COLUMNS
    if bad:
        raise ValueError(f"Excluded columns cannot be in feature_allowlist: {sorted(bad)}")
    if tuple(feature_allowlist) != APPROVED_FEATURE_COLUMNS:
        for col in feature_allowlist:
            if col not in CHANNEL_AVAILABILITY_COLUMNS:
                raise ValueError(f"Unsupported feature '{col}' in allowlist")

    lineage = verify_and_build_lineage(
        dataset_dir,
        selected_features=list(feature_allowlist),
        label_taxonomy="physiological_anomaly_v1",
        qualification_status="research_only",
        allow_superseded=False,
    )

    parquet_path = dataset_dir / f"{split}.parquet"
    if not parquet_path.exists():
        raise FileNotFoundError(f"Missing split parquet: {parquet_path}")

    table = pq.read_table(parquet_path)
    seq_ids = table["sequence_id"].to_pylist()
    pids = table["participant_id"].to_pylist()
    ts_all = table["timestamp_ms"].to_pylist()
    sr_all = table["sampling_frequency_hz"].to_pylist()
    qual_all = table["signal_quality"].to_pylist()
    synth_all = table["is_synthetic_modification"].to_pylist()

    feat_cols = [table[c].to_pylist() for c in feature_allowlist]
    avail_cols = [table[CHANNEL_AVAILABILITY_COLUMNS[c]].to_pylist() for c in feature_allowlist]

    grouped_indices: dict[str, list[int]] = {}
    for idx, sq in enumerate(seq_ids):
        grouped_indices.setdefault(sq, []).append(idx)

    sequences: list[PhysiologicalSequence] = []
    for sq, idxs in grouped_indices.items():
        idxs_sorted = sorted(idxs, key=lambda i: int(ts_all[i]))
        ts_arr = np.array([int(ts_all[i]) for i in idxs_sorted], dtype=np.int64)
        feat_arr = np.column_stack(
            [
                np.array(
                    [np.nan if col[i] is None else float(col[i]) for i in idxs_sorted],
                    dtype=np.float64,
                )
                for col in feat_cols
            ]
        )
        avail_arr = np.column_stack(
            [np.array([bool(acol[i]) for i in idxs_sorted], dtype=bool) for acol in avail_cols]
        )
        sequences.append(
            PhysiologicalSequence(
                sequence_id=sq,
                participant_id=str(pids[idxs_sorted[0]]),
                timestamps_ms=ts_arr,
                features=feat_arr,
                feature_names=tuple(feature_allowlist),
                channel_available=avail_arr,
                signal_quality=[str(qual_all[i]) for i in idxs_sorted],
                is_synthetic_modification=any(bool(synth_all[i]) for i in idxs_sorted),
                sampling_frequency_hz=float(sr_all[idxs_sorted[0]]),
            )
        )

    return LoadedPhysiologicalSplit(
        split_name=split,
        sequences=sequences,
        feature_names=tuple(feature_allowlist),
        lineage=lineage,
    )
