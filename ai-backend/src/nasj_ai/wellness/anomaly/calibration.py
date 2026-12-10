"""Controlled calibration anomaly generation and threshold calibration (never touches eval)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from nasj_ai.wellness.anomaly.data import LoadedPhysiologicalSplit, PhysiologicalSequence

NUMERICAL_ANOMALY_TYPES: tuple[str, ...] = (
    "sudden_change",
    "sustained_change",
    "gradual_drift",
    "isolated_spike",
    "motion_artifact",
)

QUALITY_ARTIFACT_TYPES: tuple[str, ...] = (
    "flatline",
    "missing_interval",
    "sensor_disconnection",
)


@dataclass(frozen=True)
class ControlledAnomalyScenario:
    """One controlled derivative sequence with explicit ground-truth labels and lineage."""

    sequence: PhysiologicalSequence
    source_sequence_id: str
    participant_id: str
    scenario_type: str
    affected_channels: tuple[str, ...]
    modified_start_idx: int
    modified_end_idx: int
    is_numerical_anomaly: np.ndarray  # bool, shape (T,)
    is_quality_artifact: np.ndarray  # bool, shape (T,)
    unsupported_input_only: bool
    seed: int
    parent_dataset_identity: str


def _clone_sequence_with_arrays(
    src: PhysiologicalSequence,
    *,
    seq_id: str,
    features: np.ndarray,
    channel_available: np.ndarray,
    signal_quality: list[str],
) -> PhysiologicalSequence:
    return PhysiologicalSequence(
        sequence_id=seq_id,
        participant_id=src.participant_id,
        timestamps_ms=src.timestamps_ms.copy(),
        features=features,
        feature_names=src.feature_names,
        channel_available=channel_available,
        signal_quality=signal_quality,
        is_synthetic_modification=True,
        sampling_frequency_hz=src.sampling_frequency_hz,
    )


def generate_calibration_scenarios(
    cal_split: LoadedPhysiologicalSplit,
    *,
    seed: int = 42,
    segment_len: int = 300,
) -> list[ControlledAnomalyScenario]:
    """Generate controlled numerical & quality-artifact scenarios strictly on calibration split."""
    if cal_split.split_name == "evaluation":
        raise PermissionError("Calibration scenario generator must never run on 'evaluation' split")

    rng = np.random.default_rng(seed)
    scenarios: list[ControlledAnomalyScenario] = []
    all_types = [*NUMERICAL_ANOMALY_TYPES, *QUALITY_ARTIFACT_TYPES]

    for seq in cal_split.sequences:
        if len(seq.timestamps_ms) < segment_len + 120:
            continue
        # Sample deterministic non-overlapping windows per sequence
        for idx_type, stype in enumerate(all_types):
            start_offset = 60 + idx_type * 240
            if start_offset + segment_len > len(seq.timestamps_ms):
                start_offset = int(rng.integers(60, len(seq.timestamps_ms) - segment_len))
            end_offset = start_offset + segment_len

            sub_feats = seq.features[start_offset:end_offset].copy()
            sub_avail = seq.channel_available[start_offset:end_offset].copy()
            sub_qual = list(seq.signal_quality[start_offset:end_offset])
            sub_ts = seq.timestamps_ms[start_offset:end_offset].copy()

            sub_src = PhysiologicalSequence(
                sequence_id=seq.sequence_id,
                participant_id=seq.participant_id,
                timestamps_ms=sub_ts,
                features=sub_feats,
                feature_names=seq.feature_names,
                channel_available=sub_avail,
                signal_quality=sub_qual,
                is_synthetic_modification=True,
                sampling_frequency_hz=seq.sampling_frequency_hz,
            )

            inj_start = 150
            inj_end = 180
            is_num = np.zeros(segment_len, dtype=bool)
            is_qual = np.zeros(segment_len, dtype=bool)
            affected: tuple[str, ...] = ("eda_us",)

            if stype == "sudden_change":
                sub_feats[inj_start:inj_end, 1] += 8.0
                is_num[inj_start:inj_end] = True
                affected = ("eda_us",)
            elif stype == "sustained_change":
                inj_end = 220
                sub_feats[inj_start:inj_end, 1] += 5.0
                is_num[inj_start:inj_end] = True
                affected = ("eda_us",)
            elif stype == "gradual_drift":
                inj_end = 240
                ramp = np.linspace(0.0, 10.0, inj_end - inj_start)
                sub_feats[inj_start:inj_end, 1] += ramp
                is_num[inj_start:inj_end] = True
                affected = ("eda_us",)
            elif stype == "isolated_spike":
                inj_end = 153
                sub_feats[inj_start:inj_end, 1] += 12.0
                is_num[inj_start:inj_end] = True
                affected = ("eda_us",)
            elif stype == "motion_artifact":
                sub_feats[inj_start:inj_end, 0] += 0.9
                is_num[inj_start:inj_end] = True
                affected = ("motion_energy",)
            elif stype == "flatline":
                sub_feats[inj_start:inj_end, :] = sub_feats[inj_start - 1 : inj_start, :]
                is_qual[inj_start:inj_end] = True
                affected = ("motion_energy", "eda_us")
            elif stype == "missing_interval":
                sub_feats[inj_start:inj_end, :] = np.nan
                sub_avail[inj_start:inj_end, :] = False
                for t in range(inj_start, inj_end):
                    sub_qual[t] = "missing"
                is_qual[inj_start:inj_end] = True
                affected = ("motion_energy", "eda_us")
            elif stype == "sensor_disconnection":
                sub_feats[inj_start:inj_end, :] = 0.0
                sub_avail[inj_start:inj_end, :] = False
                for t in range(inj_start, inj_end):
                    sub_qual[t] = "disconnected"
                is_qual[inj_start:inj_end] = True
                affected = ("motion_energy", "eda_us")

            # Verify numerical anomalies actually modified an approved channel
            if np.any(is_num):
                orig_slice = seq.features[start_offset:end_offset]
                assert not np.allclose(sub_feats[is_num], orig_slice[is_num], equal_nan=True)

            mod_seq = _clone_sequence_with_arrays(
                sub_src,
                seq_id=f"{seq.sequence_id}_cal_{stype}",
                features=sub_feats,
                channel_available=sub_avail,
                signal_quality=sub_qual,
            )
            scenarios.append(
                ControlledAnomalyScenario(
                    sequence=mod_seq,
                    source_sequence_id=seq.sequence_id,
                    participant_id=seq.participant_id,
                    scenario_type=stype,
                    affected_channels=affected,
                    modified_start_idx=inj_start,
                    modified_end_idx=inj_end,
                    is_numerical_anomaly=is_num,
                    is_quality_artifact=is_qual,
                    unsupported_input_only=False,
                    seed=seed,
                    parent_dataset_identity=cal_split.lineage.dataset_identity,
                )
            )

        # Unsupported-input benchmark: HR-only anomaly (no change to motion_energy or eda_us)
        u_start = 60
        u_end = u_start + segment_len
        u_seq = PhysiologicalSequence(
            sequence_id=f"{seq.sequence_id}_cal_unsupported_hr_only",
            participant_id=seq.participant_id,
            timestamps_ms=seq.timestamps_ms[u_start:u_end].copy(),
            features=seq.features[u_start:u_end].copy(),
            feature_names=seq.feature_names,
            channel_available=seq.channel_available[u_start:u_end].copy(),
            signal_quality=list(seq.signal_quality[u_start:u_end]),
            is_synthetic_modification=True,
            sampling_frequency_hz=seq.sampling_frequency_hz,
        )
        scenarios.append(
            ControlledAnomalyScenario(
                sequence=u_seq,
                source_sequence_id=seq.sequence_id,
                participant_id=seq.participant_id,
                scenario_type="unsupported_hr_only",
                affected_channels=(),
                modified_start_idx=150,
                modified_end_idx=180,
                is_numerical_anomaly=np.zeros(segment_len, dtype=bool),
                is_quality_artifact=np.zeros(segment_len, dtype=bool),
                unsupported_input_only=True,
                seed=seed,
                parent_dataset_identity=cal_split.lineage.dataset_identity,
            )
        )

    return scenarios


def select_calibrated_threshold(
    *,
    sweep_rows: list[dict[str, Any]],
    max_background_flags_per_hour: float = 60.0,
) -> dict[str, Any]:
    """Select threshold maximizing event/point F1 subject to background flag budget."""
    eligible = [
        r for r in sweep_rows if r["background_flags_per_hour"] <= max_background_flags_per_hour
    ]
    pool = eligible if eligible else sweep_rows
    best = max(
        pool, key=lambda r: (r["point_f1"], r["event_recall"], -r["background_flags_per_hour"])
    )
    return {
        "selected_threshold": best["threshold"],
        "selection_policy": (
            f"Maximize point F1 (tie-break: event recall, lowest background flag rate) "
            f"subject to background_flags_per_hour <= {max_background_flags_per_hour}"
        ),
        "met_background_budget": bool(eligible),
        "selected_metrics": best,
    }
