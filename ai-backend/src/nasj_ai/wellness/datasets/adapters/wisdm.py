"""WISDM smartwatch accelerometer and gyroscope adapter (UCI dataset 507)."""

from __future__ import annotations

import math
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa

from nasj_ai.wellness.contracts.common import (
    SCHEMA_VERSION,
    DevelopmentActivityLabel,
    PublicSourceMetadata,
)
from nasj_ai.wellness.contracts.imu import (
    IMU_UNITS,
    MOTION_WINDOW_ARROW_SCHEMA,
    MOTION_WINDOW_COLUMNS,
)
from nasj_ai.wellness.contracts.manifest import DatasetManifest, SplitMetadata
from nasj_ai.wellness.datasets.config import SourceConfig, WisdmPipelineConfig, config_sha256
from nasj_ai.wellness.datasets.splitting import split_participants
from nasj_ai.wellness.datasets.storage import (
    git_revision,
    publish_release,
    sha256_file,
    write_json,
    write_parquet,
)
from nasj_ai.wellness.datasets.validation import validate_activity_release
from nasj_ai.wellness.datasets.windowing import generate_segment_windows

STANDARD_GRAVITY_MS2 = 9.80665
RAD_TO_DEG = 180.0 / math.pi


@dataclass
class ParseStats:
    total_lines: int = 0
    malformed_lines: int = 0
    nonfinite_lines: int = 0
    duplicate_timestamps: int = 0
    reordered_timestamps: int = 0
    valid_samples: int = 0
    activities: Counter[str] = field(default_factory=Counter)


def resolve_wisdm_watch_dir(extracted_dir: Path) -> Path:
    """Locate the raw/watch directory inside an extracted WISDM archive."""
    candidates = [
        extracted_dir / "wisdm-dataset" / "raw" / "watch",
        extracted_dir / "raw" / "watch",
    ]
    for candidate in candidates:
        if (candidate / "accel").is_dir() and (candidate / "gyro").is_dir():
            return candidate
    raise FileNotFoundError(f"Could not locate raw/watch/accel and gyro under {extracted_dir}")


def parse_wisdm_sensor_file(
    path: Path,
) -> tuple[dict[str, tuple[np.ndarray, np.ndarray]], ParseStats]:
    """Parse one WISDM watch accel or gyro file into per-activity (timestamps_ns, xyz) arrays."""
    stats = ParseStats()
    buckets: dict[str, list[tuple[int, float, float, float]]] = {}
    prev_ts_by_act: dict[str, int] = {}

    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stats.total_lines += 1
            cleaned = line.strip().rstrip(";")
            if not cleaned:
                stats.malformed_lines += 1
                continue
            parts = cleaned.split(",")
            if len(parts) != 6:
                stats.malformed_lines += 1
                continue
            act = parts[1].strip()
            try:
                ts_ns = int(parts[2])
                x = float(parts[3])
                y = float(parts[4])
                z = float(parts[5])
            except ValueError:
                stats.malformed_lines += 1
                continue

            if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                stats.nonfinite_lines += 1
                continue

            prev_ts = prev_ts_by_act.get(act)
            if prev_ts is not None:
                if ts_ns == prev_ts:
                    stats.duplicate_timestamps += 1
                    continue
                if ts_ns < prev_ts:
                    stats.reordered_timestamps += 1
                    continue
            prev_ts_by_act[act] = ts_ns
            stats.valid_samples += 1
            stats.activities[act] += 1
            buckets.setdefault(act, []).append((ts_ns, x, y, z))

    segments: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for act, rows in buckets.items():
        arr_ts = np.array([r[0] for r in rows], dtype=np.int64)
        arr_xyz = np.array([[r[1], r[2], r[3]] for r in rows], dtype=np.float64)
        segments[act] = (arr_ts, arr_xyz)
    return segments, stats


def inspect_wisdm(extracted_dir: Path) -> dict[str, Any]:
    """Inspect extracted WISDM smartwatch files and return verified summary statistics."""
    watch_dir = resolve_wisdm_watch_dir(extracted_dir)
    accel_files = sorted((watch_dir / "accel").glob("data_*_accel_watch.txt"))
    gyro_files = sorted((watch_dir / "gyro").glob("data_*_gyro_watch.txt"))
    accel_pids = sorted(f.stem.split("_")[1] for f in accel_files)
    gyro_pids = sorted(f.stem.split("_")[1] for f in gyro_files)

    accel_total = ParseStats()
    gyro_total = ParseStats()
    for fp in accel_files:
        _, st = parse_wisdm_sensor_file(fp)
        accel_total.total_lines += st.total_lines
        accel_total.malformed_lines += st.malformed_lines
        accel_total.nonfinite_lines += st.nonfinite_lines
        accel_total.duplicate_timestamps += st.duplicate_timestamps
        accel_total.reordered_timestamps += st.reordered_timestamps
        accel_total.valid_samples += st.valid_samples
        accel_total.activities.update(st.activities)

    for fp in gyro_files:
        _, st = parse_wisdm_sensor_file(fp)
        gyro_total.total_lines += st.total_lines
        gyro_total.malformed_lines += st.malformed_lines
        gyro_total.nonfinite_lines += st.nonfinite_lines
        gyro_total.duplicate_timestamps += st.duplicate_timestamps
        gyro_total.reordered_timestamps += st.reordered_timestamps
        gyro_total.valid_samples += st.valid_samples
        gyro_total.activities.update(st.activities)

    return {
        "watch_accel_files": len(accel_files),
        "watch_gyro_files": len(gyro_files),
        "unique_participants": len(set(accel_pids) | set(gyro_pids)),
        "accel_only_participants": sorted(set(accel_pids) - set(gyro_pids)),
        "gyro_only_participants": sorted(set(gyro_pids) - set(accel_pids)),
        "accel_samples": accel_total.valid_samples,
        "gyro_samples": gyro_total.valid_samples,
        "accel_malformed": accel_total.malformed_lines,
        "gyro_malformed": gyro_total.malformed_lines,
        "activities": sorted(accel_total.activities.keys()),
    }


def _split_continuous_subsegments(
    ts_ns: np.ndarray,
    xyz: np.ndarray,
    max_gap_ms: int,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Split a sorted sensor stream wherever timestamp gap exceeds max_gap_ms."""
    if len(ts_ns) < 2:
        return []
    dt_ms = np.diff(ts_ns) / 1_000_000.0
    break_indices = np.where(dt_ms > max_gap_ms)[0] + 1
    starts = [0, *break_indices.tolist()]
    ends = [*break_indices.tolist(), len(ts_ns)]
    return [(ts_ns[s:e], xyz[s:e]) for s, e in zip(starts, ends, strict=True) if e - s >= 2]


def _synchronize_segment_to_grid(
    accel_ts_ns: np.ndarray,
    accel_g: np.ndarray,
    gyro_ts_ns: np.ndarray,
    gyro_dps: np.ndarray,
    *,
    target_hz: float,
    max_gap_ms: int,
    sync_tolerance_ms: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    """Align accel and gyro onto a uniform relative-ms grid without interpolating across gaps."""
    overlap_start_ns = max(int(accel_ts_ns[0]), int(gyro_ts_ns[0]))
    overlap_end_ns = min(int(accel_ts_ns[-1]), int(gyro_ts_ns[-1]))
    if overlap_end_ns <= overlap_start_ns:
        return None

    duration_ms = (overlap_end_ns - overlap_start_ns) / 1_000_000.0
    step_ms = 1000.0 / target_hz
    n_grid = int(math.floor(duration_ms / step_ms)) + 1
    if n_grid < 2:
        return None

    grid_rel_ms = np.arange(n_grid, dtype=np.float64) * step_ms
    grid_ns = overlap_start_ns + grid_rel_ms * 1_000_000.0

    # Check nearest-neighbor distance to ensure neither sensor has a gap > max_gap_ms.
    a_idx = np.clip(np.searchsorted(accel_ts_ns, grid_ns), 1, len(accel_ts_ns) - 1)
    a_dist_ms = (
        np.minimum(
            np.abs(grid_ns - accel_ts_ns[a_idx - 1]),
            np.abs(accel_ts_ns[a_idx] - grid_ns),
        )
        / 1_000_000.0
    )

    g_idx = np.clip(np.searchsorted(gyro_ts_ns, grid_ns), 1, len(gyro_ts_ns) - 1)
    g_dist_ms = (
        np.minimum(
            np.abs(grid_ns - gyro_ts_ns[g_idx - 1]),
            np.abs(gyro_ts_ns[g_idx] - grid_ns),
        )
        / 1_000_000.0
    )

    valid_mask = (a_dist_ms <= max_gap_ms) & (g_dist_ms <= sync_tolerance_ms)
    imputed_mask = (a_dist_ms > 1.0) | (g_dist_ms > 1.0)

    accel_grid = np.column_stack(
        [np.interp(grid_ns, accel_ts_ns, accel_g[:, axis]) for axis in range(3)]
    )
    gyro_grid = np.column_stack(
        [np.interp(grid_ns, gyro_ts_ns, gyro_dps[:, axis]) for axis in range(3)]
    )

    return (
        np.round(grid_rel_ms).astype(np.int64),
        accel_grid,
        gyro_grid,
        valid_mask,
        imputed_mask,
    )


def import_wisdm(
    *,
    extracted_dir: Path,
    archive_path: Path,
    source_cfg: SourceConfig,
    pipeline_cfg: WisdmPipelineConfig,
    output_dir: Path,
    version: str,
    seed: int,
) -> DatasetManifest:
    """Import, normalize, synchronize, split, window, and publish a WISDM dataset release."""
    release_dir = output_dir / version
    if release_dir.exists():
        raise FileExistsError(f"Dataset release already exists: {release_dir}")

    watch_dir = resolve_wisdm_watch_dir(extracted_dir)
    accel_files = sorted((watch_dir / "accel").glob("data_*_accel_watch.txt"))
    raw_pids = sorted(f.stem.split("_")[1] for f in accel_files)
    namespaced_pids = [f"wisdm_{pid}" for pid in raw_pids]

    split_map = split_participants(
        namespaced_pids,
        {
            "train": pipeline_cfg.splits.train,
            "validation": pipeline_cfg.splits.validation,
            "test": pipeline_cfg.splits.test,
        },
        seed=seed,
    )
    pid_to_split = {pid: s_name for s_name, pids in split_map.items() for pid in pids}

    windows_by_split: dict[str, list[dict[str, Any]]] = {
        "train": [],
        "validation": [],
        "test": [],
    }
    quality_stats: dict[str, Any] = {
        "imported_participants": len(raw_pids),
        "imported_recordings": 0,
        "raw_accel_samples": 0,
        "raw_gyro_samples": 0,
        "malformed_accel_lines": 0,
        "malformed_gyro_lines": 0,
        "duplicate_timestamps": 0,
        "reordered_timestamps": 0,
        "accel_only_segments_discarded": 0,
        "unsynchronized_segments_discarded": 0,
        "synchronized_segments": 0,
        "discarded_windows": 0,
        "original_activity_window_counts": Counter(),
        "mapped_activity_window_counts": Counter(),
    }

    for raw_pid in raw_pids:
        ns_pid = f"wisdm_{raw_pid}"
        split_name = pid_to_split[ns_pid]
        af = watch_dir / "accel" / f"data_{raw_pid}_accel_watch.txt"
        gf = watch_dir / "gyro" / f"data_{raw_pid}_gyro_watch.txt"
        if not gf.exists():
            continue

        asegs, astats = parse_wisdm_sensor_file(af)
        gsegs, gstats = parse_wisdm_sensor_file(gf)
        quality_stats["raw_accel_samples"] += astats.valid_samples
        quality_stats["raw_gyro_samples"] += gstats.valid_samples
        quality_stats["malformed_accel_lines"] += astats.malformed_lines
        quality_stats["malformed_gyro_lines"] += gstats.malformed_lines
        quality_stats["duplicate_timestamps"] += (
            astats.duplicate_timestamps + gstats.duplicate_timestamps
        )
        quality_stats["reordered_timestamps"] += (
            astats.reordered_timestamps + gstats.reordered_timestamps
        )

        for act_code, (ats, axyz) in sorted(asegs.items()):
            quality_stats["imported_recordings"] += 1
            if act_code not in gsegs:
                quality_stats["accel_only_segments_discarded"] += 1
                continue

            mapped_label: DevelopmentActivityLabel = pipeline_cfg.label_mapping.get(
                act_code, "other"
            )
            orig_name = source_cfg.activity_key.get(act_code, act_code)
            gts, gxyz = gsegs[act_code]

            # Normalize units: m/s^2 -> g, rad/s -> deg/s
            accel_g = axyz / STANDARD_GRAVITY_MS2
            gyro_dps = gxyz * RAD_TO_DEG

            subsegments = _split_continuous_subsegments(ats, accel_g, pipeline_cfg.max_gap_ms)
            for sub_idx, (sub_ats, sub_ag) in enumerate(subsegments):
                synced = _synchronize_segment_to_grid(
                    sub_ats,
                    sub_ag,
                    gts,
                    gyro_dps,
                    target_hz=pipeline_cfg.target_sampling_frequency_hz,
                    max_gap_ms=pipeline_cfg.max_gap_ms,
                    sync_tolerance_ms=pipeline_cfg.sync_tolerance_ms,
                )
                if synced is None:
                    quality_stats["unsynchronized_segments_discarded"] += 1
                    continue

                quality_stats["synchronized_segments"] += 1
                grid_ms, a_grid, g_grid, valid_mask, imputed_mask = synced
                seg_id = f"seg_{act_code}_{sub_idx:02d}"
                wins, discarded = generate_segment_windows(
                    participant_id=ns_pid,
                    source_segment_id=seg_id,
                    timestamps_ms=grid_ms,
                    accel_g=a_grid,
                    gyro_dps=g_grid,
                    valid_mask=valid_mask,
                    imputed_mask=imputed_mask,
                    original_activity_label=orig_name,
                    mapped_activity_label=mapped_label,
                    split=split_name,
                    sampling_frequency_hz=pipeline_cfg.target_sampling_frequency_hz,
                    window_duration_s=pipeline_cfg.window_duration_s,
                    window_overlap=pipeline_cfg.window_overlap,
                    min_valid_coverage=pipeline_cfg.min_valid_coverage,
                    data_provenance="public_research",
                    preprocessing_version=pipeline_cfg.preprocessing_version,
                )
                quality_stats["discarded_windows"] += discarded
                for _w in wins:
                    quality_stats["original_activity_window_counts"][orig_name] += 1
                    quality_stats["mapped_activity_window_counts"][mapped_label] += 1
                windows_by_split[split_name].extend(wins)

    # Stage all artifacts atomically before publishing
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir, prefix=f".staging_{version}_") as tmp:
        staging = Path(tmp)
        file_checksums: dict[str, str] = {}
        splits_meta: dict[str, SplitMetadata] = {}
        total_label_dist: Counter[str] = Counter()
        total_records = 0

        for split_name, rows in windows_by_split.items():
            filename = f"{split_name}.parquet"
            columns_dict = {col: [r[col] for r in rows] for col in MOTION_WINDOW_COLUMNS}
            table = pa.table(columns_dict, schema=MOTION_WINDOW_ARROW_SCHEMA)
            parquet_path = staging / filename
            write_parquet(table, parquet_path)

            checksum = sha256_file(parquet_path)
            file_checksums[filename] = checksum
            label_dist = Counter(r["mapped_activity_label"] for r in rows)
            total_label_dist.update(label_dist)
            total_records += len(rows)

            splits_meta[split_name] = SplitMetadata(
                filename=filename,
                num_records=len(rows),
                num_sessions=len({(r["participant_id"], r["source_segment_id"]) for r in rows}),
                participant_ids=split_map[split_name],
                label_distribution=dict(sorted(label_dist.items())),
                sha256=checksum,
            )

        write_json(split_map, staging / "participant_splits.json")
        write_json(pipeline_cfg.label_mapping, staging / "label_mapping.json")
        write_json(pipeline_cfg.model_dump(mode="json"), staging / "preprocessing_config.json")
        quality_report = {
            **{k: v for k, v in quality_stats.items() if not isinstance(v, Counter)},
            "original_activity_window_counts": dict(
                sorted(quality_stats["original_activity_window_counts"].items())
            ),
            "mapped_activity_window_counts": dict(
                sorted(quality_stats["mapped_activity_window_counts"].items())
            ),
        }
        write_json(quality_report, staging / "quality_report.json")
        for meta_name in (
            "participant_splits.json",
            "label_mapping.json",
            "preprocessing_config.json",
            "quality_report.json",
        ):
            file_checksums[meta_name] = sha256_file(staging / meta_name)

        archive_sha = sha256_file(archive_path)
        transformations = [
            "Excluded smartphone and ARFF files; selected raw/watch/accel and raw/watch/gyro.",
            f"Normalized acceleration from m/s^2 to g (divide by {STANDARD_GRAVITY_MS2}).",
            "Normalized angular velocity from rad/s to deg/s (multiply by 180/pi).",
            f"Synchronized accel & gyro onto {pipeline_cfg.target_sampling_frequency_hz} Hz grid.",
            f"Sliced into {pipeline_cfg.window_duration_s}s windows with "
            f"{int(pipeline_cfg.window_overlap * 100)}% overlap after participant splitting.",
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
            archive_sha256=archive_sha,
            archive_size_bytes=archive_path.stat().st_size,
            adapter_version=pipeline_cfg.adapter_version,
            transformation_history=transformations,
            original_units=source_cfg.original_units,
            normalized_units=IMU_UNITS,
            original_activity_labels=sorted(source_cfg.activity_key.values()),
            reviewed_mapped_labels={
                source_cfg.activity_key[k]: v for k, v in pipeline_cfg.label_mapping.items()
            },
        )
        manifest = DatasetManifest(
            dataset_name="wisdm_watch_activity",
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
                "sampling_frequency_hz": pipeline_cfg.target_sampling_frequency_hz,
                "window_duration_s": pipeline_cfg.window_duration_s,
                "window_overlap": pipeline_cfg.window_overlap,
                "units": IMU_UNITS,
            },
            num_sessions=sum(s.num_sessions for s in splits_meta.values()),
            num_records=total_records,
            label_distribution=dict(sorted(total_label_dist.items())),
            scenario_distribution={"public_watch_adl": total_records},
            splits=splits_meta,
            file_checksums=file_checksums,
            window_counts={k: v.num_records for k, v in splits_meta.items()},
            quality_summary=quality_report,
            transformation_history=transformations,
            content_reproducible=True,
            byte_reproducible=False,
            known_limitations=pipeline_cfg.known_limitations,
        )
        write_json(manifest.model_dump(mode="json"), staging / "manifest.json")
        publish_release(staging, release_dir)

    return validate_activity_release(release_dir)
