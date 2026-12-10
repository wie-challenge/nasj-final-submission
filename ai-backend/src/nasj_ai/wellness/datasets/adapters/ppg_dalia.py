"""PPG-DaLiA physiological dataset adapter (UCI dataset 495) with restricted unpickling."""

from __future__ import annotations

import io
import pickle
import tempfile
from collections import Counter
from datetime import UTC, datetime
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
from pydantic import Field

from nasj_ai.schemas.common import Identifier, StrictModel
from nasj_ai.wellness.contracts.common import (
    SCHEMA_VERSION,
    AnomalyLabel,
    PublicSourceMetadata,
    VersionStr,
)
from nasj_ai.wellness.contracts.manifest import DatasetManifest, SplitMetadata
from nasj_ai.wellness.contracts.physiological import PHYSIOLOGICAL_UNITS
from nasj_ai.wellness.datasets.config import SourceConfig, config_sha256
from nasj_ai.wellness.datasets.generators.anomalies import inject_controlled_anomaly
from nasj_ai.wellness.datasets.splitting import split_participants
from nasj_ai.wellness.datasets.storage import (
    git_revision,
    publish_release,
    sha256_file,
    verify_release,
    write_json,
    write_parquet,
)

# Operational schema: excludes reference_hr_bpm, activity_code, and anomaly annotations.
PPG_DALIA_OPERATIONAL_SCHEMA = pa.schema(
    [
        pa.field("schema_version", pa.string(), nullable=False),
        pa.field("participant_id", pa.string(), nullable=False),
        pa.field("sequence_id", pa.string(), nullable=False),
        pa.field("sample_index", pa.int64(), nullable=False),
        pa.field("timestamp_ms", pa.int64(), nullable=False),
        pa.field("sampling_frequency_hz", pa.float64(), nullable=False),
        pa.field("heart_rate_est_bpm", pa.float64(), nullable=True),
        pa.field("motion_energy", pa.float64(), nullable=True),
        pa.field("eda_us", pa.float64(), nullable=True),
        pa.field("ppg_bvp_rms", pa.float64(), nullable=True),
        pa.field("hr_est_available", pa.bool_(), nullable=False),
        pa.field("motion_available", pa.bool_(), nullable=False),
        pa.field("eda_available", pa.bool_(), nullable=False),
        pa.field("signal_quality", pa.string(), nullable=False),
        pa.field("is_synthetic_modification", pa.bool_(), nullable=False),
        pa.field("split", pa.string(), nullable=False),
        pa.field("data_provenance", pa.string(), nullable=False),
    ]
)

PPG_DALIA_ANNOTATION_SCHEMA = pa.schema(
    [
        pa.field("participant_id", pa.string(), nullable=False),
        pa.field("sequence_id", pa.string(), nullable=False),
        pa.field("source_sequence_id", pa.string(), nullable=False),
        pa.field("sample_index", pa.int64(), nullable=False),
        pa.field("timestamp_ms", pa.int64(), nullable=False),
        pa.field("reference_hr_bpm", pa.float64(), nullable=True),
        pa.field("activity_code", pa.int32(), nullable=True),
        pa.field("is_synthetic_modification", pa.bool_(), nullable=False),
        pa.field("anomaly_label", pa.string(), nullable=False),
        pa.field("anomaly_category", pa.string(), nullable=False),
        pa.field("is_anomaly", pa.bool_(), nullable=False),
        pa.field("injection_type", pa.string(), nullable=True),
        pa.field("injection_seed", pa.int64(), nullable=True),
        pa.field("split", pa.string(), nullable=False),
    ]
)

_ALLOWED_PICKLE_GLOBALS: set[tuple[str, str]] = {
    ("builtins", "slice"),
    ("numpy", "dtype"),
    ("numpy", "ndarray"),
    ("numpy.core.multiarray", "_reconstruct"),
    ("numpy._core.multiarray", "_reconstruct"),
    ("numpy.core.multiarray", "scalar"),
    ("numpy._core.multiarray", "scalar"),
    ("numpy.core.numeric", "_frombuffer"),
    ("numpy._core.numeric", "_frombuffer"),
}


class RestrictedUnpickler(pickle.Unpickler):
    """Restricted unpickler allowing only safe builtins and NumPy array reconstruction."""

    def find_class(self, module: str, name: str) -> Any:
        if (module, name) in _ALLOWED_PICKLE_GLOBALS:
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"Blocked unsafe pickle global: {module}.{name}")


def safe_load_ppg_dalia_pkl(path: Path) -> dict[str, Any]:
    """Load a PPG-DaLiA subject .pkl file using RestrictedUnpickler."""
    raw_bytes = path.read_bytes()
    data = RestrictedUnpickler(io.BytesIO(raw_bytes), encoding="latin1").load()
    if not isinstance(data, dict):
        raise ValueError(f"Expected dict in {path}, got {type(data).__name__}")
    return data


class PpgDaliaSplitConfig(StrictModel):
    reference: int = Field(ge=1)
    calibration: int = Field(ge=1)
    evaluation: int = Field(ge=1)


class PpgDaliaPipelineConfig(StrictModel):
    dataset_name: Identifier = "ppg_dalia"
    adapter_version: VersionStr = "0.1.0"
    preprocessing_version: VersionStr = "0.1.0"
    target_sampling_frequency_hz: float = Field(default=1.0, gt=0.0, le=10.0)
    splits: PpgDaliaSplitConfig
    injection_types: list[AnomalyLabel] = Field(min_length=1)
    known_limitations: list[str] = Field(min_length=1)


def resolve_ppg_dalia_subject_files(extracted_dir: Path) -> list[Path]:
    """Locate S*.pkl subject files inside extracted PPG-DaLiA directory."""
    files = sorted(extracted_dir.rglob("S*.pkl"))
    # Filter to files named S<num>.pkl
    subject_files = [f for f in files if f.parent.name == f.stem and f.stem[1:].isdigit()]
    if not subject_files:
        raise FileNotFoundError(f"No S*.pkl subject files found under {extracted_dir}")
    return sorted(subject_files, key=lambda p: int(p.stem[1:]))


def inspect_ppg_dalia(extracted_dir: Path) -> dict[str, Any]:
    """Inspect extracted PPG-DaLiA subject files and return verified summary statistics."""
    files = resolve_ppg_dalia_subject_files(extracted_dir)
    participants: list[str] = []
    total_duration_s = 0.0
    channels_seen: set[str] = set()

    for fp in files:
        data = safe_load_ppg_dalia_pkl(fp)
        participants.append(fp.stem)
        wrist = data["signal"]["wrist"]
        channels_seen.update(wrist.keys())
        bvp = np.asarray(wrist["BVP"])
        total_duration_s += len(bvp) / 64.0

    return {
        "num_participants": len(files),
        "participants": participants,
        "wrist_channels": sorted(channels_seen),
        "total_duration_hours": round(total_duration_s / 3600.0, 2),
        "bvp_hz": 64.0,
        "acc_hz": 32.0,
        "eda_hz": 4.0,
        "reference_hr_hz": 0.5,
    }


def _estimate_ppg_hr_1hz(bvp_64hz: np.ndarray, n_seconds: int) -> tuple[np.ndarray, np.ndarray]:
    """Causal FFT bandpass (0.7-3.2 Hz) HR estimator over trailing 8s windows at 1 Hz."""
    fs = 64.0
    win_len = 8 * 64
    hr_est = np.full(n_seconds, np.nan, dtype=np.float64)
    bvp_rms = np.full(n_seconds, np.nan, dtype=np.float64)

    for sec in range(n_seconds):
        end = min(len(bvp_64hz), (sec + 1) * 64)
        start = max(0, end - win_len)
        seg = bvp_64hz[start:end]
        if len(seg) < 128 or not np.all(np.isfinite(seg)):
            continue
        bvp_rms[sec] = float(np.sqrt(np.mean(seg**2)))
        centered = seg - np.mean(seg)
        if np.std(centered) < 1e-6:
            continue
        windowed = centered * np.hanning(len(centered))
        freqs = np.fft.rfftfreq(len(windowed), d=1.0 / fs)
        mag = np.abs(np.fft.rfft(windowed))
        band = (freqs >= 0.7) & (freqs <= 3.2)
        if not np.any(band):
            continue
        peak_freq = float(freqs[band][int(np.argmax(mag[band]))])
        hr_est[sec] = peak_freq * 60.0

    return hr_est, bvp_rms


def _extract_subject_1hz(
    data: dict[str, Any],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Extract wrist BVP, ACC, EDA, and reference HR/activity aligned to 1 Hz."""
    wrist = data["signal"]["wrist"]
    bvp = np.asarray(wrist["BVP"], dtype=np.float64).reshape(-1)
    acc_raw = np.asarray(wrist["ACC"], dtype=np.float64)  # PPG-DaLiA wrist ACC is already in g
    eda = np.asarray(wrist["EDA"], dtype=np.float64).reshape(-1)
    ref_hr_05hz = np.asarray(data["label"], dtype=np.float64).reshape(-1)
    act_4hz = np.asarray(data["activity"], dtype=np.int32).reshape(-1)

    n_seconds = min(len(bvp) // 64, len(acc_raw) // 32, len(eda) // 4, len(ref_hr_05hz) * 2)
    hr_est, bvp_rms = _estimate_ppg_hr_1hz(bvp, n_seconds)

    acc_blocks = acc_raw[: n_seconds * 32].reshape(n_seconds, 32, 3)
    acc_mag = np.linalg.norm(acc_blocks, axis=2)
    motion_energy = np.sqrt(np.mean((acc_mag - 1.0) ** 2, axis=1))

    eda_1hz = np.mean(eda[: n_seconds * 4].reshape(n_seconds, 4), axis=1)
    # label[k] covers [2k, 2k+8); align to causal window ending at sec = 2k + 7 (shift by 6s)
    ref_hr_1hz = np.full(n_seconds, np.nan, dtype=np.float64)
    for k, val in enumerate(ref_hr_05hz):
        target_sec = 2 * k + 7
        if target_sec < n_seconds:
            ref_hr_1hz[target_sec] = val
    act_1hz = act_4hz[: n_seconds * 4 : 4][:n_seconds]
    return hr_est, motion_energy, eda_1hz, bvp_rms, ref_hr_1hz, act_1hz


def import_ppg_dalia(
    *,
    extracted_dir: Path,
    archive_path: Path,
    source_cfg: SourceConfig,
    pipeline_cfg: PpgDaliaPipelineConfig,
    output_dir: Path,
    version: str,
    seed: int,
) -> DatasetManifest:
    """Import PPG-DaLiA wrist signals, inject controlled anomalies, and publish release."""
    release_dir = output_dir / version
    if release_dir.exists():
        raise FileExistsError(f"Dataset release already exists: {release_dir}")

    subject_files = resolve_ppg_dalia_subject_files(extracted_dir)
    namespaced_pids = [f"ppg_dalia_{fp.stem}" for fp in subject_files]
    split_map = split_participants(
        namespaced_pids,
        {
            "reference": pipeline_cfg.splits.reference,
            "calibration": pipeline_cfg.splits.calibration,
            "evaluation": pipeline_cfg.splits.evaluation,
        },
        seed=seed,
    )
    pid_to_split = {pid: s_name for s_name, pids in split_map.items() for pid in pids}

    op_rows_by_split: dict[str, list[dict[str, Any]]] = {
        "reference": [],
        "calibration": [],
        "evaluation": [],
    }
    eval_annotations: list[dict[str, Any]] = []
    hr_errors: list[float] = []
    injected_counts: Counter[str] = Counter()

    for fp in subject_files:
        ns_pid = f"ppg_dalia_{fp.stem}"
        split_name = pid_to_split[ns_pid]
        data = safe_load_ppg_dalia_pkl(fp)
        hr_est, motion_e, eda_us, bvp_rms, ref_hr, act_code = _extract_subject_1hz(data)

        valid_hr = np.isfinite(hr_est) & np.isfinite(ref_hr)
        if np.any(valid_hr):
            hr_errors.extend(np.abs(hr_est[valid_hr] - ref_hr[valid_hr]).tolist())

        seq_id = f"{ns_pid}_orig"
        n = len(hr_est)
        for idx in range(n):
            hr_val = None if not np.isfinite(hr_est[idx]) else float(hr_est[idx])
            mot_val = None if not np.isfinite(motion_e[idx]) else float(motion_e[idx])
            eda_val = None if not np.isfinite(eda_us[idx]) else float(eda_us[idx])
            rms_val = None if not np.isfinite(bvp_rms[idx]) else float(bvp_rms[idx])
            op_rows_by_split[split_name].append(
                {
                    "schema_version": SCHEMA_VERSION,
                    "participant_id": ns_pid,
                    "sequence_id": seq_id,
                    "sample_index": idx,
                    "timestamp_ms": (idx + 1) * 1000,
                    "sampling_frequency_hz": 1.0,
                    "heart_rate_est_bpm": hr_val,
                    "motion_energy": mot_val,
                    "eda_us": eda_val,
                    "ppg_bvp_rms": rms_val,
                    "hr_est_available": hr_val is not None,
                    "motion_available": mot_val is not None,
                    "eda_available": eda_val is not None,
                    "signal_quality": "valid" if hr_val is not None else "noisy",
                    "is_synthetic_modification": False,
                    "split": split_name,
                    "data_provenance": "public_research",
                }
            )
            if split_name == "evaluation":
                eval_annotations.append(
                    {
                        "participant_id": ns_pid,
                        "sequence_id": seq_id,
                        "source_sequence_id": seq_id,
                        "sample_index": idx,
                        "timestamp_ms": (idx + 1) * 1000,
                        "reference_hr_bpm": (
                            float(ref_hr[idx]) if np.isfinite(ref_hr[idx]) else None
                        ),
                        "activity_code": int(act_code[idx]),
                        "is_synthetic_modification": False,
                        "anomaly_label": "normal",
                        "anomaly_category": "none",
                        "is_anomaly": False,
                        "injection_type": None,
                        "injection_seed": None,
                        "split": split_name,
                    }
                )

        # Create controlled synthetic-anomaly derivatives ONLY inside evaluation split
        if split_name == "evaluation":
            # Use a clean 180s slice (or full length if shorter) for each injection type
            slice_len = min(180, n)
            base_hr = np.where(np.isfinite(hr_est[:slice_len]), hr_est[:slice_len], 75.0)
            for inj_idx, inj_type in enumerate(pipeline_cfg.injection_types):
                inj_seed = seed + inj_idx * 17 + int(fp.stem[1:])
                res = inject_controlled_anomaly(
                    source_sequence_id=seq_id,
                    heart_rate_bpm=base_hr,
                    motion_energy=motion_e[:slice_len],
                    eda_or_gsr=eda_us[:slice_len],
                    injection_type=inj_type,
                    seed=inj_seed,
                )
                mod_seq_id = f"{ns_pid}_inj_{inj_type}"
                injected_counts[inj_type] += 1
                for idx in range(slice_len):
                    hr_v = (
                        None
                        if not np.isfinite(res.heart_rate_bpm[idx])
                        else float(res.heart_rate_bpm[idx])
                    )
                    mot_v = (
                        None
                        if not np.isfinite(res.motion_energy[idx])
                        else float(res.motion_energy[idx])
                    )
                    eda_v = (
                        None
                        if res.eda_or_gsr is None or not np.isfinite(res.eda_or_gsr[idx])
                        else float(res.eda_or_gsr[idx])
                    )
                    op_rows_by_split[split_name].append(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "participant_id": ns_pid,
                            "sequence_id": mod_seq_id,
                            "sample_index": idx,
                            "timestamp_ms": (idx + 1) * 1000,
                            "sampling_frequency_hz": 1.0,
                            "heart_rate_est_bpm": hr_v,
                            "motion_energy": mot_v,
                            "eda_us": eda_v,
                            "ppg_bvp_rms": float(bvp_rms[idx])
                            if np.isfinite(bvp_rms[idx])
                            else None,
                            "hr_est_available": hr_v is not None,
                            "motion_available": mot_v is not None,
                            "eda_available": eda_v is not None,
                            "signal_quality": res.signal_quality[idx],
                            "is_synthetic_modification": True,
                            "split": split_name,
                            "data_provenance": "public_research",
                        }
                    )
                    eval_annotations.append(
                        {
                            "participant_id": ns_pid,
                            "sequence_id": mod_seq_id,
                            "source_sequence_id": seq_id,
                            "sample_index": idx,
                            "timestamp_ms": (idx + 1) * 1000,
                            "reference_hr_bpm": float(ref_hr[idx])
                            if np.isfinite(ref_hr[idx])
                            else None,
                            "activity_code": int(act_code[idx]),
                            "is_synthetic_modification": True,
                            "anomaly_label": res.anomaly_label[idx],
                            "anomaly_category": res.anomaly_category[idx],
                            "is_anomaly": bool(res.is_anomaly[idx]),
                            "injection_type": inj_type,
                            "injection_seed": inj_seed,
                            "split": split_name,
                        }
                    )

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir, prefix=f".staging_{version}_") as tmp:
        staging = Path(tmp)
        file_checksums: dict[str, str] = {}
        splits_meta: dict[str, SplitMetadata] = {}
        total_records = 0

        for split_name, rows in op_rows_by_split.items():
            filename = f"{split_name}.parquet"
            cols = {f.name: [r[f.name] for r in rows] for f in PPG_DALIA_OPERATIONAL_SCHEMA}
            table = pa.table(cols, schema=PPG_DALIA_OPERATIONAL_SCHEMA)
            parquet_path = staging / filename
            write_parquet(table, parquet_path)
            checksum = sha256_file(parquet_path)
            file_checksums[filename] = checksum
            total_records += len(rows)
            splits_meta[split_name] = SplitMetadata(
                filename=filename,
                num_records=len(rows),
                num_sessions=len({r["sequence_id"] for r in rows}),
                participant_ids=split_map[split_name],
                label_distribution={split_name: len(rows)},
                sha256=checksum,
            )

        ann_cols = {
            f.name: [r[f.name] for r in eval_annotations] for f in PPG_DALIA_ANNOTATION_SCHEMA
        }
        ann_table = pa.table(ann_cols, schema=PPG_DALIA_ANNOTATION_SCHEMA)
        ann_path = staging / "evaluation_annotations.parquet"
        write_parquet(ann_table, ann_path)
        file_checksums["evaluation_annotations.parquet"] = sha256_file(ann_path)

        mae_bpm = round(float(np.mean(hr_errors)), 2) if hr_errors else None
        quality_report = {
            "num_participants": len(subject_files),
            "hr_estimator_mae_bpm": mae_bpm,
            "injected_sequence_counts": dict(sorted(injected_counts.items())),
            "split_record_counts": {k: len(v) for k, v in op_rows_by_split.items()},
        }
        write_json(split_map, staging / "participant_splits.json")
        write_json(pipeline_cfg.model_dump(mode="json"), staging / "preprocessing_config.json")
        write_json(quality_report, staging / "quality_report.json")
        for meta_name in (
            "participant_splits.json",
            "preprocessing_config.json",
            "quality_report.json",
        ):
            file_checksums[meta_name] = sha256_file(staging / meta_name)

        transformations = [
            "Extracted wrist BVP (64 Hz), ACC (32 Hz, g), EDA (4 Hz, uS) via RestrictedUnpickler.",
            "Excluded chest ECG, respiration, and skin temperature from operational features.",
            "Computed 1 Hz RMS motion energy from wrist ACC (already in g).",
            "Estimated 1 Hz heart rate from wrist BVP via causal 8s 0.7-3.2 Hz FFT baseline.",
            "Generated controlled synthetic-anomaly derivatives inside evaluation split only.",
        ]
        source_meta = PublicSourceMetadata(
            dataset_name=source_cfg.dataset_name,
            original_source_id=source_cfg.original_source_id,
            official_url=source_cfg.official_url,
            doi=source_cfg.doi,
            dataset_release=source_cfg.dataset_release,
            license=source_cfg.license,
            attribution=source_cfg.attribution,
            archive_filename=archive_path.name,
            archive_sha256=sha256_file(archive_path),
            archive_size_bytes=archive_path.stat().st_size,
            adapter_version=pipeline_cfg.adapter_version,
            transformation_history=transformations,
            original_units=source_cfg.original_units,
            normalized_units=PHYSIOLOGICAL_UNITS,
        )
        manifest = DatasetManifest(
            dataset_name="ppg_dalia_physiological",
            dataset_version=version,
            schema_version=SCHEMA_VERSION,
            created_at=datetime.now(tz=UTC),
            generator_version=pipeline_cfg.adapter_version,
            generator_seed=seed,
            config_checksum=config_sha256(pipeline_cfg),
            data_origin="public_research",
            source_metadata=source_meta,
            source_revision=git_revision(Path.cwd()),
            preprocessing_version=pipeline_cfg.preprocessing_version,
            dependency_versions={
                "numpy": pkg_version("numpy"),
                "pandas": pkg_version("pandas"),
                "pyarrow": pkg_version("pyarrow"),
                "pydantic": pkg_version("pydantic"),
            },
            sampling_config={
                "sampling_frequency_hz": 1.0,
                "units": PHYSIOLOGICAL_UNITS,
            },
            num_sessions=sum(s.num_sessions for s in splits_meta.values()),
            num_records=total_records,
            label_distribution=dict(sorted(injected_counts.items())),
            scenario_distribution={"public_wrist_dalia": total_records},
            splits=splits_meta,
            file_checksums=file_checksums,
            quality_summary=quality_report,
            transformation_history=transformations,
            content_reproducible=True,
            byte_reproducible=False,
            known_limitations=pipeline_cfg.known_limitations,
        )
        write_json(manifest.model_dump(mode="json"), staging / "manifest.json")
        publish_release(staging, release_dir)

    return verify_release(release_dir)
