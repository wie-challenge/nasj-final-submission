"""Safe extraction for checksum-verified, ignored qualification artifacts."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

METADATA_NAME = "qualification-bundle.json"
MAX_UNCOMPRESSED_BYTES = 1_000_000_000
MAX_COMPRESSED_BYTES = 750_000_000
MAX_MEMBER_COUNT = 100_000
MAX_MANIFEST_BYTES = 16_000_000
MAX_TAR_STREAM_BYTES = (
    MAX_UNCOMPRESSED_BYTES + MAX_MANIFEST_BYTES + MAX_MEMBER_COUNT * 1024 + 10_240
)
ALLOWED_PREFIXES = (
    PurePosixPath("data/processed/"),
    PurePosixPath("data/sources/"),
    PurePosixPath("models/artifacts/"),
    PurePosixPath("iot/embedded/models/model_fp32.hpp"),
)


def _allowed_member(name: str) -> bool:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts:
        return False
    if path == PurePosixPath(METADATA_NAME):
        return True
    return any(path == prefix or prefix in path.parents for prefix in ALLOWED_PREFIXES)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_revision(repository: Path) -> str:
    return subprocess.check_output(
        ["git", "-C", str(repository), "rev-parse", "HEAD"], text=True
    ).strip()


def create_bundle(
    *,
    repository_root: Path,
    iot_header: Path,
    output: Path,
    max_uncompressed_bytes: int = MAX_UNCOMPRESSED_BYTES,
) -> dict[str, Any]:
    """Write a reproducible gzip tar plus a sidecar with source and archive digests."""
    import io

    if repository_root.is_symlink() or iot_header.is_symlink():
        raise ValueError("bundle source roots and header must not be symlinks")
    root = repository_root.resolve()
    if (root / "data").is_symlink() or (root / "models").is_symlink():
        raise ValueError("bundle source ancestor directories must not be symlinks")
    if any(parent.is_symlink() for parent in iot_header.parents[:3]):
        raise ValueError("IoT header ancestor directories must not be symlinks")
    header = iot_header.resolve()
    output = output.resolve()
    if (
        header.name != "model_fp32.hpp"
        or header.parent.name != "models"
        or header.parent.parent.name != "embedded"
        or header.parent.parent.parent.name != "iot"
    ):
        raise ValueError("IoT header must be iot/embedded/models/model_fp32.hpp")
    processed = root / "data" / "processed"
    source_metadata = root / "data" / "sources"
    artifacts = root / "models" / "artifacts"
    if (
        not processed.is_dir()
        or processed.is_symlink()
        or not source_metadata.is_dir()
        or source_metadata.is_symlink()
        or not artifacts.is_dir()
        or artifacts.is_symlink()
        or not header.is_file()
    ):
        raise FileNotFoundError(
            "expected data/processed, models/artifacts, and an IoT model_fp32.hpp"
        )
    iot_root = header.parents[2]
    if output.is_relative_to(root) or output.is_relative_to(iot_root) or output == header:
        raise ValueError("qualification archive must be stored outside both source repositories")

    files: list[tuple[str, Path]] = []
    for directory in (processed, source_metadata, artifacts):
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"symlink is not allowed in bundle input: {path}")
            if path.is_file():
                files.append((path.relative_to(root).as_posix(), path))
    files.append(("iot/embedded/models/model_fp32.hpp", header))
    files.sort(key=lambda pair: pair[0])
    uncompressed_size = sum(path.stat().st_size for _, path in files)
    if uncompressed_size > max_uncompressed_bytes:
        raise ValueError(
            f"bundle input exceeds {max_uncompressed_bytes} byte limit: {uncompressed_size}"
        )

    licenses: dict[str, list[str]] = {}
    missing_license_manifests: list[str] = []
    lineage: list[dict[str, Any]] = []

    def collect_licenses(value: Any, file_name: str, key_path: str = "") -> list[str]:
        found: list[str] = []
        if isinstance(value, dict):
            for key, item in value.items():
                nested_path = f"{key_path}.{key}" if key_path else str(key)
                if str(key).lower() == "license" and isinstance(item, str) and item:
                    licenses.setdefault(item, []).append(f"{file_name}:{nested_path}")
                    found.append(item)
                found.extend(collect_licenses(item, file_name, nested_path))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                found.extend(collect_licenses(item, file_name, f"{key_path}[{index}]"))
        return found

    for name, path in files:
        manifest: dict[str, Any] | None = None
        try:
            if path.suffix == ".json":
                parsed = json.loads(path.read_text(encoding="utf-8"))
                manifest = parsed if isinstance(parsed, dict) else None
            elif path.suffix in {".yaml", ".yml"}:
                parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
                manifest = parsed if isinstance(parsed, dict) else None
            elif path.suffix == ".md" and path.name.lower() == "readme.md":
                readme = path.read_text(encoding="utf-8")
                match = re.search(r"(?im)^license:\s*([^\s]+)\s*$", readme)
                if match:
                    licenses.setdefault(match.group(1), []).append(f"{name}:license")
        except (UnicodeDecodeError, json.JSONDecodeError, yaml.YAMLError):
            continue
        if manifest is None:
            continue
        license_values = collect_licenses(manifest, name)
        if Path(name).name == "manifest.json" and not license_values:
            missing_license_manifests.append(name)
        if name.startswith("data/processed/") and Path(name).name == "manifest.json":
            source_metadata = manifest.get("source_metadata", {})
            lineage.append(
                {
                    "manifest": name,
                    "dataset": manifest.get("dataset_name"),
                    "version": manifest.get("dataset_version"),
                    "source_archive_sha256": source_metadata.get("archive_sha256")
                    if isinstance(source_metadata, dict)
                    else None,
                    "preprocessing_version": manifest.get("preprocessing_version"),
                    "generator_version": manifest.get("generator_version"),
                    "config_checksum": manifest.get("config_checksum"),
                    "licenses": license_values,
                }
            )

    entries = [
        {"path": name, "size_bytes": path.stat().st_size, "sha256": _sha256(path)}
        for name, path in files
    ]
    metadata = {
        "schema_version": 1,
        "source_revisions": {
            "ai_backend": _git_revision(root),
            "iot_header": _git_revision(header.parents[2]),
            "packager_files_dirty": bool(
                subprocess.check_output(
                    [
                        "git",
                        "-C",
                        str(root),
                        "status",
                        "--porcelain",
                        "--",
                        "src/nasj_ai/mlops/qualification_bundle.py",
                        "scripts/create_wellness_qualification_bundle.py",
                        "scripts/unpack_wellness_qualification_bundle.py",
                    ],
                    text=True,
                ).strip()
            ),
        },
        "contents": entries,
        "uncompressed_size_bytes": uncompressed_size,
        "uncompressed_size_limit_bytes": max_uncompressed_bytes,
        "dataset_lineage": lineage,
        "source_metadata_files": [name for name, _ in files if name.startswith("data/sources/")],
        "license_inventory": licenses,
        "manifests_without_declared_license": missing_license_manifests,
        "reproduction": {
            "command": (
                "uv run --frozen python scripts/create_wellness_qualification_bundle.py "
                "--iot-header <iot-model-header> --output <path>"
            ),
            "safe_extraction": (
                "the unpack command verifies allowlisted members, sizes and SHA-256 values "
                "and rejects links and special files"
            ),
        },
    }
    metadata_bytes = (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    try:
        with temporary.open("wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
                with tarfile.open(
                    fileobj=compressed, mode="w|", format=tarfile.PAX_FORMAT
                ) as archive:
                    for name, path in files:
                        info = archive.gettarinfo(str(path), arcname=name)
                        info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        info.mtime = 0
                        info.mode = 0o644
                        with path.open("rb") as stream:
                            archive.addfile(info, stream)
                    info = tarfile.TarInfo(METADATA_NAME)
                    info.size = len(metadata_bytes)
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mtime = 0
                    info.mode = 0o644
                    archive.addfile(info, io.BytesIO(metadata_bytes))
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)

    sidecar = {
        **metadata,
        "archive": {
            "path": output.name,
            "size_bytes": output.stat().st_size,
            "sha256": _sha256(output),
        },
    }
    sidecar_path = output.with_suffix(output.suffix + ".manifest.json")
    temporary_sidecar = sidecar_path.with_suffix(sidecar_path.suffix + ".tmp")
    try:
        temporary_sidecar.write_text(
            json.dumps(sidecar, sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )
        os.replace(temporary_sidecar, sidecar_path)
    finally:
        temporary_sidecar.unlink(missing_ok=True)
    return sidecar


def _same_tree(source: Path, destination: Path) -> bool:
    if not destination.is_dir() or destination.is_symlink():
        return False
    if any(path.is_symlink() for path in destination.rglob("*")):
        return False
    source_files = {path.relative_to(source) for path in source.rglob("*") if path.is_file()}
    destination_files = {
        path.relative_to(destination) for path in destination.rglob("*") if path.is_file()
    }
    source_dirs = {path.relative_to(source) for path in source.rglob("*") if path.is_dir()}
    destination_dirs = {
        path.relative_to(destination) for path in destination.rglob("*") if path.is_dir()
    }
    if source_files != destination_files or source_dirs != destination_dirs:
        return False
    return all(
        _sha256(source / relative) == _sha256(destination / relative) for relative in source_files
    )


def _install_tree(source: Path, destination: Path) -> None:
    if destination.exists() or destination.is_symlink():
        if _same_tree(source, destination):
            return
        raise ValueError(f"destination contains files outside this exact bundle: {destination}")
    temporary = destination.with_name(destination.name + ".qualification-tmp")
    if temporary.exists():
        raise ValueError(f"stale qualification extraction path exists: {temporary}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, temporary)
    os.replace(temporary, destination)


def _check_tree_destination(source: Path, destination: Path) -> None:
    if destination.exists() or destination.is_symlink():
        if not _same_tree(source, destination):
            raise ValueError(f"destination contains files outside this exact bundle: {destination}")


def install_bundle(archive_path: Path, repository_root: Path, *, expected_sha256: str) -> None:
    """Verify a trusted archive digest, then safely install only exact allowlisted contents."""
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("expected archive SHA-256 must be 64 lowercase hex characters")
    if archive_path.stat().st_size > MAX_COMPRESSED_BYTES:
        raise ValueError("qualification archive exceeds the compressed size limit")
    if _sha256(archive_path) != expected_sha256:
        raise ValueError("qualification archive SHA-256 does not match trusted digest")

    sidecar_path = archive_path.with_suffix(archive_path.suffix + ".manifest.json")
    if sidecar_path.is_file():
        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
        archive_record = sidecar.get("archive", {})
        if (
            archive_record.get("sha256") != expected_sha256
            or archive_record.get("size_bytes") != archive_path.stat().st_size
        ):
            raise ValueError("archive sidecar does not match the trusted digest or size")

    with tempfile.TemporaryDirectory(prefix="nasj-qualification-bundle-") as temp:
        staging = Path(temp)
        tar_path = staging / "bundle.tar"
        decompressed_size = 0
        with gzip.open(archive_path, mode="rb") as compressed, tar_path.open("wb") as unpacked:
            while chunk := compressed.read(1024 * 1024):
                decompressed_size += len(chunk)
                if decompressed_size > MAX_TAR_STREAM_BYTES:
                    raise ValueError(
                        "qualification archive exceeds the decompressed tar size limit"
                    )
                unpacked.write(chunk)

        with tarfile.open(tar_path, mode="r:") as archive:
            members = archive.getmembers()
            if not members:
                raise ValueError("qualification bundle is empty")
            if len(members) > MAX_MEMBER_COUNT:
                raise ValueError("qualification archive exceeds the member-count limit")
            for member in members:
                if not _allowed_member(member.name):
                    raise ValueError(f"bundle member is not allowlisted: {member.name}")
                if not member.isfile():
                    raise ValueError(f"bundle member must be a regular file: {member.name}")

            manifests = [member for member in members if member.name == METADATA_NAME]
            if len(manifests) != 1 or manifests[0].size > MAX_MANIFEST_BYTES:
                raise ValueError("bundle must contain exactly one qualification-bundle.json")
            manifest_stream = archive.extractfile(manifests[0])
            if manifest_stream is None:
                raise ValueError("qualification bundle manifest cannot be read")
            metadata = json.loads(manifest_stream.read())
            if metadata.get("schema_version") != 1 or not isinstance(
                metadata.get("contents"), list
            ):
                raise ValueError("unsupported or malformed qualification bundle manifest")

            declared: dict[str, dict[str, Any]] = {}
            for entry in metadata["contents"]:
                if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                    raise ValueError("qualification bundle content entry is malformed")
                if entry["path"] in declared or not _allowed_member(entry["path"]):
                    raise ValueError("qualification bundle content path is duplicate or disallowed")
                declared[entry["path"]] = entry
            actual = [member for member in members if member.name != METADATA_NAME]
            actual_by_name = {member.name: member for member in actual}
            if len(actual_by_name) != len(actual) or set(declared) != set(actual_by_name):
                raise ValueError("archive members do not match the qualification bundle manifest")

            total_bytes = sum(member.size for member in actual)
            if total_bytes > MAX_UNCOMPRESSED_BYTES:
                raise ValueError("qualification bundle exceeds the safe extraction limit")
            if metadata.get("uncompressed_size_bytes") != total_bytes:
                raise ValueError(
                    "qualification bundle declared size does not match archive headers"
                )

            for name, member in actual_by_name.items():
                entry = declared[name]
                if (
                    not isinstance(entry.get("size_bytes"), int)
                    or entry["size_bytes"] < 0
                    or entry["size_bytes"] != member.size
                    or not isinstance(entry.get("sha256"), str)
                    or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
                ):
                    raise ValueError(f"bundle member metadata is invalid: {name}")
                stream = archive.extractfile(member)
                if stream is None:
                    raise ValueError(f"bundle member cannot be read: {name}")
                digest = hashlib.sha256()
                size = 0
                while chunk := stream.read(1024 * 1024):
                    digest.update(chunk)
                    size += len(chunk)
                    if size > member.size:
                        raise ValueError("qualification member exceeds declared size")
                if size != entry.get("size_bytes") or digest.hexdigest() != entry.get("sha256"):
                    raise ValueError(f"bundle member integrity mismatch: {name}")

            archive.extractall(staging / "extracted", members=members, filter="data")
            staging = staging / "extracted"
            staged_data = staging / "data" / "processed"
            staged_sources = staging / "data" / "sources"
            staged_models = staging / "models" / "artifacts"
            staged_iot_header = staging / "iot" / "embedded" / "models" / "model_fp32.hpp"
            if (
                not staged_data.is_dir()
                or not staged_sources.is_dir()
                or not staged_models.is_dir()
                or not staged_iot_header.is_file()
            ):
                raise ValueError(
                    "bundle must contain data/processed, data/sources, models/artifacts and "
                    "iot/embedded/models/model_fp32.hpp"
                )
            iot_header = repository_root.parent / "iot" / "embedded" / "models" / "model_fp32.hpp"
            data_destination = repository_root / "data" / "processed"
            sources_destination = repository_root / "data" / "sources"
            models_destination = repository_root / "models" / "artifacts"
            iot_header_temporary = iot_header.with_name(iot_header.name + ".qualification-tmp")
            if (repository_root / "data").is_symlink() or (repository_root / "models").is_symlink():
                raise ValueError("qualification install ancestor directories must not be symlinks")
            if any(parent.is_symlink() for parent in iot_header.parents[:3]):
                raise ValueError("IoT install ancestor directories must not be symlinks")
            temporary_paths = (
                data_destination.with_name(data_destination.name + ".qualification-tmp"),
                sources_destination.with_name(sources_destination.name + ".qualification-tmp"),
                models_destination.with_name(models_destination.name + ".qualification-tmp"),
                iot_header_temporary,
            )
            if any(path.exists() or path.is_symlink() for path in temporary_paths):
                raise ValueError("stale qualification install temporary path exists")
            _check_tree_destination(staged_data, data_destination)
            _check_tree_destination(staged_sources, sources_destination)
            _check_tree_destination(staged_models, models_destination)
            if iot_header.exists() or iot_header.is_symlink():
                if iot_header.is_symlink() or _sha256(iot_header) != _sha256(staged_iot_header):
                    raise ValueError(
                        f"IoT header exists and does not match this bundle: {iot_header}"
                    )

            _install_tree(staged_data, data_destination)
            _install_tree(staged_sources, sources_destination)
            _install_tree(staged_models, models_destination)
            if not iot_header.exists():
                iot_header.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(staged_iot_header, iot_header_temporary)
                os.replace(iot_header_temporary, iot_header)
