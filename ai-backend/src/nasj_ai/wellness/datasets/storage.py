"""Atomic dataset storage, safe archive extraction, Parquet I/O, and checksum verification."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from nasj_ai.wellness.contracts.manifest import DatasetManifest


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_expected_sha256(path: Path, expected: str | None) -> str:
    """Verify a file against a pinned source digest and return its actual digest."""
    actual = sha256_file(path)
    if expected is not None and actual != expected:
        raise ValueError(f"SHA-256 mismatch for '{path.name}': expected {expected}, got {actual}")
    return actual


def git_revision(cwd: Path | None = None) -> str | None:
    """Return current git HEAD commit hash if available, else None."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
        )
        rev = result.stdout.strip()
        return rev if len(rev) >= 7 else None
    except (OSError, subprocess.SubprocessError):
        return None


def safe_extract_zip(zip_path: Path, target_dir: Path) -> list[str]:
    """Extract a zip archive safely, rejecting path traversal entries."""
    target_dir.mkdir(parents=True, exist_ok=True)
    root = target_dir.resolve()
    extracted: list[str] = []
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            dest = (root / member.filename).resolve()
            if not str(dest).startswith(f"{root}/") and dest != root:
                raise ValueError(f"Unsafe archive entry path: {member.filename}")
            extracted.append(member.filename)
        archive.extractall(root)
    return extracted


def download_file(
    url: str,
    dest_path: Path,
    *,
    min_free_bytes: int = 1024 * 1024 * 1024,
    timeout_s: float = 120.0,
) -> Path:
    """Download a file with disk-space verification and .part resume support."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if dest_path.exists() and dest_path.stat().st_size > 0:
        return dest_path

    usage = shutil.disk_usage(dest_path.parent)
    if usage.free < min_free_bytes:
        raise RuntimeError(
            f"Insufficient disk space in {dest_path.parent}: "
            f"{usage.free} bytes free < {min_free_bytes} required"
        )

    part_path = dest_path.with_suffix(dest_path.suffix + ".part")
    existing_bytes = part_path.stat().st_size if part_path.exists() else 0
    headers = {"Range": f"bytes={existing_bytes}-"} if existing_bytes > 0 else {}

    with httpx.Client(follow_redirects=True, timeout=timeout_s) as client:
        with client.stream("GET", url, headers=headers) as response:
            if response.status_code == 416 and part_path.exists():
                part_path.replace(dest_path)
                return dest_path
            response.raise_for_status()
            mode = "ab" if response.status_code == 206 and existing_bytes > 0 else "wb"
            with part_path.open(mode) as handle:
                for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                    handle.write(chunk)

    part_path.replace(dest_path)
    return dest_path


def write_parquet(table: pa.Table, path: Path) -> None:
    """Write a PyArrow Table to Parquet with deterministic compression."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path, compression="snappy")


def read_parquet(path: Path) -> pa.Table:
    """Read a Parquet file into a PyArrow Table."""
    return pq.read_table(path)


def write_json(data: Any, path: Path) -> None:
    """Write formatted JSON to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def publish_release(staging_dir: Path, release_dir: Path) -> None:
    """Atomically publish a staged dataset release, refusing to overwrite existing releases."""
    if release_dir.exists():
        raise FileExistsError(f"Dataset release already exists: {release_dir}")
    release_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_dir.rename(release_dir)


def verify_release(release_dir: Path) -> DatasetManifest:
    """Validate manifest.json and verify SHA-256 checksums of all listed artifacts."""
    manifest_path = release_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing manifest.json in {release_dir}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = DatasetManifest.model_validate(raw)

    for filename, expected_hash in manifest.file_checksums.items():
        artifact = release_dir / filename
        if not artifact.exists():
            raise FileNotFoundError(f"Missing artifact '{filename}' listed in manifest")
        actual_hash = sha256_file(artifact)
        if actual_hash != expected_hash:
            raise ValueError(
                f"Checksum mismatch for '{filename}': expected {expected_hash}, got {actual_hash}"
            )
    return manifest
