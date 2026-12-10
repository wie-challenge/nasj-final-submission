"""Dataset lineage verification and reproducibility metadata collection."""

from __future__ import annotations

import platform
import subprocess
import sys
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Any

from pydantic import Field

from nasj_ai.schemas.common import Identifier, StrictModel
from nasj_ai.wellness.contracts.common import DataProvenance, Sha256Hex, VersionStr
from nasj_ai.wellness.datasets.storage import sha256_file, verify_release

# Superseded releases blocked from ordinary experiments unless explicitly authorized.
SUPERSEDED_DATASET_RELEASES: dict[tuple[str, str], str] = {
    ("ppg_dalia_physiological", "v0.1.0"): (
        "Superseded by v0.1.2 (ACC unit, causal windowing, and availability timestamp fixes)"
    ),
    ("ppg_dalia_physiological", "v0.1.1"): ("Superseded by v0.1.2 (availability timestamp fix)"),
}

# Bookkeeping and evaluation-only columns that must never enter operational model features.
DISALLOWED_FEATURE_COLUMNS: frozenset[str] = frozenset(
    {
        "participant_id",
        "session_id",
        "sequence_id",
        "source_sequence_id",
        "window_id",
        "reference_hr_bpm",
        "activity_code",
        "anomaly_label",
        "anomaly_category",
        "is_anomaly",
        "injection_type",
        "injection_seed",
        "is_synthetic_modification",
        "scenario_id",
        "split",
    }
)


class DatasetLineageRecord(StrictModel):
    """Verified dataset lineage metadata recorded in MLflow."""

    dataset_name: Identifier
    dataset_version: VersionStr
    dataset_identity: str = Field(min_length=1, max_length=128)
    source_dataset: str = Field(min_length=1, max_length=128)
    source_archive_checksum: Sha256Hex | None = None
    manifest_checksum: Sha256Hex
    schema_version: VersionStr
    adapter_version: VersionStr | None = None
    preprocessing_version: VersionStr | None = None
    config_checksum: Sha256Hex
    participant_split_checksum: Sha256Hex | None = None
    selected_features: list[str] = Field(min_length=1)
    label_taxonomy: str = Field(min_length=1, max_length=64)
    data_provenance: DataProvenance
    license: str = Field(min_length=1, max_length=128)
    qualification_status: str = Field(min_length=1, max_length=64)


def verify_and_build_lineage(
    release_dir: Path,
    *,
    selected_features: list[str],
    label_taxonomy: str,
    qualification_status: str,
    allow_superseded: bool = False,
) -> DatasetLineageRecord:
    """Verify release integrity, check superseded status and feature leakage, and build lineage."""
    leaked = set(selected_features) & DISALLOWED_FEATURE_COLUMNS
    if leaked:
        raise ValueError(f"Disallowed feature columns in selected_features: {sorted(leaked)}")

    manifest = verify_release(release_dir)
    key = (manifest.dataset_name, manifest.dataset_version)
    if key in SUPERSEDED_DATASET_RELEASES and not allow_superseded:
        raise ValueError(
            f"Dataset {key[0]} {key[1]} is superseded: {SUPERSEDED_DATASET_RELEASES[key]}"
        )

    manifest_sha = sha256_file(release_dir / "manifest.json")
    splits_file = release_dir / "participant_splits.json"
    split_sha = sha256_file(splits_file) if splits_file.exists() else None

    if manifest.source_metadata is not None:
        source_dataset = manifest.source_metadata.original_source_id
        archive_sha = manifest.source_metadata.archive_sha256
        adapter_ver = manifest.source_metadata.adapter_version
        license_name = manifest.source_metadata.license
    else:
        source_dataset = manifest.dataset_name
        archive_sha = None
        adapter_ver = manifest.generator_version
        license_name = "internal-synthetic-fixture"

    return DatasetLineageRecord(
        dataset_name=manifest.dataset_name,
        dataset_version=manifest.dataset_version,
        dataset_identity=f"{manifest.dataset_name}:{manifest.dataset_version}:{manifest_sha[:12]}",
        source_dataset=source_dataset,
        source_archive_checksum=archive_sha,
        manifest_checksum=manifest_sha,
        schema_version=manifest.schema_version,
        adapter_version=adapter_ver,
        preprocessing_version=manifest.preprocessing_version,
        config_checksum=manifest.config_checksum,
        participant_split_checksum=split_sha,
        selected_features=selected_features,
        label_taxonomy=label_taxonomy,
        data_provenance=manifest.data_origin,
        license=license_name,
        qualification_status=qualification_status,
    )


def collect_reproducibility_metadata(
    *,
    config_checksum: str,
    seed: int,
    stage: str = "development",
    repo_dir: Path | None = None,
    lockfile_path: Path | None = None,
) -> dict[str, Any]:
    """Collect safe reproducibility metadata without logging secrets or env vars."""
    cwd = repo_dir or Path.cwd()
    git_sha: str | None = None
    git_dirty = True
    try:
        sha_res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
        )
        git_sha = sha_res.stdout.strip()
        status_res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
        )
        git_dirty = bool(status_res.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        git_sha = None
        git_dirty = True

    lock_path = lockfile_path or (cwd / "uv.lock")
    lock_sha = sha256_file(lock_path) if lock_path.exists() else None

    packages: dict[str, str] = {}
    for pkg in ("mlflow-skinny", "numpy", "pandas", "pyarrow", "pydantic"):
        try:
            packages[pkg] = pkg_version(pkg)
        except PackageNotFoundError:
            continue

    return {
        "git_commit_sha": git_sha or "unknown",
        "git_dirty": git_dirty,
        "eligible_for_approval": not git_dirty and git_sha is not None,
        "python_version": sys.version.split()[0],
        "os_platform": platform.system(),
        "machine_arch": platform.machine(),
        "package_versions": packages,
        "uv_lock_sha256": lock_sha or "unavailable",
        "config_checksum": config_checksum,
        "seed": seed,
        "stage": stage,
    }
