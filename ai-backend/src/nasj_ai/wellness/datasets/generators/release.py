"""Generate reproducible synthetic activity and physiological dataset releases."""

from __future__ import annotations

import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
from pydantic import Field

from nasj_ai.schemas.common import StrictModel
from nasj_ai.wellness.contracts.common import SCHEMA_VERSION, ActivityLabel
from nasj_ai.wellness.contracts.imu import IMU_ARROW_SCHEMA, IMU_COLUMNS, IMU_UNITS
from nasj_ai.wellness.contracts.manifest import DatasetManifest, SplitMetadata
from nasj_ai.wellness.contracts.physiological import (
    PHYSIOLOGICAL_ARROW_SCHEMA,
    PHYSIOLOGICAL_COLUMNS,
    PHYSIOLOGICAL_UNITS,
)
from nasj_ai.wellness.datasets.config import config_sha256
from nasj_ai.wellness.datasets.generators.anomalies import INJECTION_TYPES
from nasj_ai.wellness.datasets.generators.imu import generate_synthetic_imu_session
from nasj_ai.wellness.datasets.generators.physiological import (
    generate_synthetic_physiological_session,
)
from nasj_ai.wellness.datasets.splitting import split_participants
from nasj_ai.wellness.datasets.storage import (
    git_revision,
    publish_release,
    sha256_file,
    verify_release,
    write_json,
    write_parquet,
)


class SyntheticDatasetConfig(StrictModel):
    generator_version: str = "0.1.0"
    sampling_frequency_hz: float = Field(default=20.0, gt=0.0, le=100.0)
    imu_duration_s: float = Field(default=10.0, gt=0.0, le=600.0)
    physiological_sampling_frequency_hz: float = Field(default=1.0, gt=0.0, le=20.0)
    physiological_duration_s: float = Field(default=60.0, gt=0.0, le=3600.0)
    num_participants: int = Field(default=6, ge=3, le=100)
    known_limitations: list[str] = Field(min_length=1)


def generate_synthetic_releases(
    *,
    cfg: SyntheticDatasetConfig,
    output_dir: Path,
    version: str,
    seed: int,
) -> tuple[DatasetManifest, DatasetManifest]:
    """Generate both synthetic activity and synthetic physiological Parquet releases."""
    act_manifest = _generate_synthetic_activity(
        cfg=cfg,
        release_dir=output_dir / "activity" / version,
        version=version,
        seed=seed,
    )
    phys_manifest = _generate_synthetic_physiological(
        cfg=cfg,
        release_dir=output_dir / "physiological" / version,
        version=version,
        seed=seed,
    )
    return act_manifest, phys_manifest


def _generate_synthetic_activity(
    *,
    cfg: SyntheticDatasetConfig,
    release_dir: Path,
    version: str,
    seed: int,
) -> DatasetManifest:
    if release_dir.exists():
        raise FileExistsError(f"Dataset release already exists: {release_dir}")

    pids = [f"synth_p{idx + 1:03d}" for idx in range(cfg.num_participants)]
    n_train = max(1, cfg.num_participants - 2)
    split_map = split_participants(pids, {"train": n_train, "validation": 1, "test": 1}, seed=seed)
    activities: tuple[ActivityLabel, ...] = ("working", "walking", "resting", "unknown")

    release_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=release_dir.parent, prefix=f".staging_{version}_") as tmp:
        staging = Path(tmp)
        file_checksums: dict[str, str] = {}
        splits_meta: dict[str, SplitMetadata] = {}
        total_labels: Counter[str] = Counter()
        total_records = 0

        for split_name, split_pids in split_map.items():
            rows: list[dict[str, Any]] = []
            for p_idx, pid in enumerate(split_pids):
                for a_idx, act in enumerate(activities):
                    rows.extend(
                        generate_synthetic_imu_session(
                            participant_id=pid,
                            session_id=f"{pid}_{act}",
                            activity_label=act,
                            duration_s=cfg.imu_duration_s,
                            sampling_frequency_hz=cfg.sampling_frequency_hz,
                            seed=seed + p_idx * 100 + a_idx,
                            scenario_id=f"synthetic_{act}",
                            generator_version=cfg.generator_version,
                        )
                    )
            filename = f"{split_name}.parquet"
            table = pa.table(
                {col: [r[col] for r in rows] for col in IMU_COLUMNS},
                schema=IMU_ARROW_SCHEMA,
            )
            parquet_path = staging / filename
            write_parquet(table, parquet_path)
            checksum = sha256_file(parquet_path)
            file_checksums[filename] = checksum
            lbls = Counter(r["activity_label"] for r in rows)
            total_labels.update(lbls)
            total_records += len(rows)
            splits_meta[split_name] = SplitMetadata(
                filename=filename,
                num_records=len(rows),
                num_sessions=len(split_pids) * len(activities),
                participant_ids=split_pids,
                label_distribution=dict(sorted(lbls.items())),
                sha256=checksum,
            )

        manifest = DatasetManifest(
            dataset_name="synthetic_imu_activity",
            dataset_version=version,
            schema_version=SCHEMA_VERSION,
            created_at=datetime.now(tz=UTC),
            generator_version=cfg.generator_version,
            generator_seed=seed,
            config_checksum=config_sha256(cfg),
            data_origin="synthetic",
            source_revision=git_revision(Path.cwd()),
            sampling_config={
                "sampling_frequency_hz": cfg.sampling_frequency_hz,
                "duration_s": cfg.imu_duration_s,
                "units": IMU_UNITS,
            },
            num_sessions=sum(s.num_sessions for s in splits_meta.values()),
            num_records=total_records,
            label_distribution=dict(sorted(total_labels.items())),
            scenario_distribution={"synthetic_fixture": total_records},
            splits=splits_meta,
            file_checksums=file_checksums,
            known_limitations=cfg.known_limitations,
        )
        write_json(manifest.model_dump(mode="json"), staging / "manifest.json")
        publish_release(staging, release_dir)
    return verify_release(release_dir)


def _generate_synthetic_physiological(
    *,
    cfg: SyntheticDatasetConfig,
    release_dir: Path,
    version: str,
    seed: int,
) -> DatasetManifest:
    if release_dir.exists():
        raise FileExistsError(f"Dataset release already exists: {release_dir}")

    pids = [f"synth_p{idx + 1:03d}" for idx in range(cfg.num_participants)]
    n_norm = max(1, cfg.num_participants // 2)
    split_map = split_participants(
        pids,
        {"normal": n_norm, "evaluation": cfg.num_participants - n_norm},
        seed=seed,
    )

    release_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=release_dir.parent, prefix=f".staging_{version}_") as tmp:
        staging = Path(tmp)
        file_checksums: dict[str, str] = {}
        splits_meta: dict[str, SplitMetadata] = {}
        total_labels: Counter[str] = Counter()
        total_scenarios: Counter[str] = Counter()
        total_records = 0

        for split_name, split_pids in split_map.items():
            rows: list[dict[str, Any]] = []
            for p_idx, pid in enumerate(split_pids):
                if split_name == "normal":
                    rows.extend(
                        generate_synthetic_physiological_session(
                            participant_id=pid,
                            session_id=f"{pid}_normal",
                            duration_s=cfg.physiological_duration_s,
                            sampling_frequency_hz=cfg.physiological_sampling_frequency_hz,
                            seed=seed + p_idx,
                            include_gsr=True,
                            anomaly_type="normal",
                            scenario_id="normal_variation",
                            generator_version=cfg.generator_version,
                        )
                    )
                else:
                    for a_idx, inj_type in enumerate(INJECTION_TYPES):
                        rows.extend(
                            generate_synthetic_physiological_session(
                                participant_id=pid,
                                session_id=f"{pid}_{inj_type}",
                                duration_s=cfg.physiological_duration_s,
                                sampling_frequency_hz=cfg.physiological_sampling_frequency_hz,
                                seed=seed + p_idx * 100 + a_idx,
                                include_gsr=True,
                                anomaly_type=inj_type,
                                scenario_id=f"scenario_{inj_type}",
                                generator_version=cfg.generator_version,
                            )
                        )
            filename = f"{split_name}.parquet"
            table = pa.table(
                {col: [r[col] for r in rows] for col in PHYSIOLOGICAL_COLUMNS},
                schema=PHYSIOLOGICAL_ARROW_SCHEMA,
            )
            parquet_path = staging / filename
            write_parquet(table, parquet_path)
            checksum = sha256_file(parquet_path)
            file_checksums[filename] = checksum
            lbls = Counter(r["anomaly_label"] for r in rows)
            scens = Counter(r["scenario_id"] for r in rows)
            total_labels.update(lbls)
            total_scenarios.update(scens)
            total_records += len(rows)
            splits_meta[split_name] = SplitMetadata(
                filename=filename,
                num_records=len(rows),
                num_sessions=len({r["session_id"] for r in rows}),
                participant_ids=split_pids,
                label_distribution=dict(sorted(lbls.items())),
                sha256=checksum,
            )

        manifest = DatasetManifest(
            dataset_name="synthetic_physiological",
            dataset_version=version,
            schema_version=SCHEMA_VERSION,
            created_at=datetime.now(tz=UTC),
            generator_version=cfg.generator_version,
            generator_seed=seed,
            config_checksum=config_sha256(cfg),
            data_origin="synthetic",
            source_revision=git_revision(Path.cwd()),
            sampling_config={
                "sampling_frequency_hz": cfg.physiological_sampling_frequency_hz,
                "duration_s": cfg.physiological_duration_s,
                "units": PHYSIOLOGICAL_UNITS,
            },
            num_sessions=sum(s.num_sessions for s in splits_meta.values()),
            num_records=total_records,
            label_distribution=dict(sorted(total_labels.items())),
            scenario_distribution=dict(sorted(total_scenarios.items())),
            splits=splits_meta,
            file_checksums=file_checksums,
            known_limitations=cfg.known_limitations,
        )
        write_json(manifest.model_dump(mode="json"), staging / "manifest.json")
        publish_release(staging, release_dir)
    return verify_release(release_dir)
