"""Private storage and transactional publication of verified research bytes."""

import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .archive import CHUNK, JSON_LIMIT, Rejected, create_private, parse_json, require
from .kumo_package import ARCHIVE, FROZEN, Identity, open_regular, source_limit, validate

DEFAULT_STORAGE = Path.home() / ".local/share/nasj/research/kumo/packages/sha256"
MIN_FREE = 4 * 1024**3
SERVING_ROOTS = tuple(
    map(
        Path,
        (
            "/srv/nasj-ai",
            "/srv/nasj-ai-releases",
            "/var/lib/nasj-ai-deploy",
            "/var/www",
            "/usr/share/nginx/html",
            "/var/lib/docker",
        ),
    )
)
RECEIPT = "receipt.json"


def private(path: Path, *, directory: bool) -> os.stat_result:
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    require(
        kind(info.st_mode)
        and info.st_uid == os.getuid()
        and not info.st_mode & 0o077
        and (directory or info.st_nlink == 1),
        "Unsafe private storage entry",
        "SECURITY_REJECTION",
    )
    return info


def storage_path(path: Path, *, create: bool = False) -> Path:
    path = path.expanduser().absolute()
    require(
        ".." not in path.parts and path != Path(path.anchor),
        "Unsafe storage path",
        "SECURITY_REJECTION",
    )
    require(
        not any(path.is_relative_to(root) for root in SERVING_ROOTS),
        "Storage must be outside known serving and deployment roots",
        "SECURITY_REJECTION",
    )
    require(
        not any(
            part in {"public_html", "public", "models", "mlruns", "mlartifacts"}
            for part in path.parts
        ),
        "Storage overlaps a public, model, or MLflow directory",
        "SECURITY_REJECTION",
    )
    for part in (*reversed(path.parents), path):
        require(
            not part.is_symlink()
            and not (part / ".git").exists()
            and not (part / ".git").is_symlink(),
            "Storage must be outside Git and symlink-free",
            "SECURITY_REJECTION",
        )
        if not part.exists() and create:
            part.mkdir(mode=0o700, exist_ok=True)
        if part.exists():
            info = part.lstat()
            require(
                stat.S_ISDIR(info.st_mode)
                and info.st_uid in {0, os.getuid()}
                and (not info.st_mode & 0o022 or bool(info.st_mode & stat.S_ISVTX)),
                "Unsafe storage ancestor",
                "SECURITY_REJECTION",
            )
    if path.exists():
        private(path, directory=True)
    return path


def revision() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=Path(__file__).resolve().parent,
        check=True,
        capture_output=True,
        text=True,
        timeout=5,
    )
    value = result.stdout.strip()
    require(re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", value), "Invalid repository revision")
    return value


def encode(record: dict[str, Any]) -> bytes:
    return (json.dumps(record, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode()


def build_receipt(report: dict[str, Any], git_revision: str) -> dict[str, Any]:
    receipt = {
        **report,
        "receipt_schema_version": 1,
        "importer_version": "1.0.0",
        "imported_at_utc": datetime.now(UTC).isoformat(),
        "repository_revision": git_revision,
        "final_import_status": "IMPORTED",
    }
    receipt["receipt_identity"] = hashlib.sha256(encode(receipt)).hexdigest()
    return receipt


def verify_extracted(root: Path, expected: dict[str, tuple[int, str]]) -> None:
    private(root, directory=True)
    seen = set()
    directories = {str(parent) for p in expected for parent in Path(p).parents}

    def fail_walk(error: OSError) -> None:
        raise error

    for directory, folders, files in os.walk(root, onerror=fail_walk):
        base = Path(directory)
        for folder in folders:
            child = base / folder
            private(child, directory=True)
            require(str(child.relative_to(root)) in directories, "Unexpected directory")
        for name in files:
            child = base / name
            relative = str(child.relative_to(root))
            size = private(child, directory=False).st_size
            require(
                relative in expected and size == expected[relative][0],
                "Unexpected extracted file or size",
            )
            with open_regular(child) as handle:
                require(
                    hashlib.file_digest(handle, "sha256").hexdigest() == expected[relative][1],
                    f"Extracted digest mismatch: {relative}",
                )
            seen.add(relative)
    require(seen == expected.keys(), "Missing extracted files")


def verified_result(package: Path, identity: Identity, status: str) -> dict[str, Any]:
    private(package, directory=True)
    require(
        {p.name for p in package.iterdir()} == {"original", "artifacts", RECEIPT},
        "Unexpected stored package inventory",
    )
    original = package / "original"
    private(original, directory=True)
    require(
        {p.name for p in original.iterdir()} == identity.hashes.keys(),
        "Unexpected original inventory",
    )
    for name in identity.hashes:
        private(original / name, directory=False)
    report, expected = validate(original, identity)
    verify_extracted(package / "artifacts", expected)
    path = package / RECEIPT
    private(path, directory=False)
    with open_regular(path) as handle:
        raw = handle.read(JSON_LIMIT + 1)
    require(len(raw) <= JSON_LIMIT, "Oversized receipt")
    receipt = parse_json(raw)
    require(
        all(receipt.get(key) == value for key, value in report.items()), "Receipt lineage mismatch"
    )
    fields = {
        "receipt_schema_version",
        "importer_version",
        "imported_at_utc",
        "repository_revision",
        "final_import_status",
        "receipt_identity",
    }
    require(
        receipt.keys() == report.keys() | fields
        and receipt["receipt_schema_version"] == 1
        and receipt["importer_version"] == "1.0.0"
        and receipt["final_import_status"] == "IMPORTED",
        "Invalid receipt schema",
    )
    require(
        isinstance(receipt["repository_revision"], str)
        and re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", receipt["repository_revision"]),
        "Invalid receipt revision",
    )
    try:
        timestamp = datetime.fromisoformat(receipt["imported_at_utc"])
    except (TypeError, ValueError) as exc:
        raise Rejected("Invalid receipt timestamp") from exc
    receipt_id = receipt.pop("receipt_identity")
    require(
        timestamp.tzinfo == UTC and receipt_id == hashlib.sha256(encode(receipt)).hexdigest(),
        "Receipt verification failed",
    )
    return {
        "status": status,
        "package": str(package),
        "receipt_identity": receipt_id,
        "receipt_sha256": hashlib.sha256(raw).hexdigest(),
        "verification": report,
    }


def sync_directory(path: Path) -> None:
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def copy_original(source: Path, destination: Path, identity: Identity) -> None:
    destination.mkdir(mode=0o700)
    for name in identity.hashes:
        with open_regular(source / name) as reader, create_private(destination / name) as writer:
            limit = source_limit(name, identity)
            while chunk := reader.read(min(CHUNK, limit + 1)):
                limit -= len(chunk)
                require(limit >= 0, f"Source exceeds copy limit: {name}")
                writer.write(chunk)


def sync_tree(root: Path) -> None:
    for directory, _, files in os.walk(root, topdown=False):
        path = Path(directory)
        for name in files:
            with open_regular(path / name) as handle:
                os.fsync(handle.fileno())
        sync_directory(path)


def import_package(source: Path, storage: Path, identity: Identity = FROZEN) -> dict[str, Any]:
    require(source.is_dir(), "Source directory is missing")
    with_files = source.resolve()
    for name in identity.hashes:
        with open_regular(with_files / name) as handle:
            require(
                os.fstat(handle.fileno()).st_size <= source_limit(name, identity),
                f"Source exceeds size limit: {name}",
            )
    destination = storage_path(storage)
    require(
        not with_files.is_relative_to(destination),
        "Source directory must be outside the destination store",
        "SECURITY_REJECTION",
    )
    root = storage_path(destination, create=True)
    return _transaction(with_files, root, identity)


def _transaction(source: Path, root: Path, identity: Identity) -> dict[str, Any]:
    digest = identity.hashes[ARCHIVE]
    complete, staging = root / digest, root / f".staging-{digest}"
    lock = root / f".lock-{digest}"
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "r+b") as handle:
        private(lock, directory=False)
        fcntl.flock(handle, fcntl.LOCK_EX)
        recovered = staging.exists() or staging.is_symlink()
        if recovered:
            private(staging, directory=True)
            require(staging.stat().st_dev == root.stat().st_dev, "Staging filesystem differs")
            marker = staging / "owner"
            if any(staging.iterdir()):
                private(marker, directory=False)
                with open_regular(marker) as token:
                    require(
                        token.read(65) == digest.encode(),
                        "Unknown staging ownership",
                        "SECURITY_REJECTION",
                    )
            shutil.rmtree(staging)
        if complete.exists() or complete.is_symlink():
            validate(source, identity)
            result = verified_result(complete, identity, "ALREADY_IMPORTED")
        else:
            require(
                shutil.disk_usage(root).free >= MIN_FREE,
                "Storage requires at least 4 GiB free",
                "INSUFFICIENT_STORAGE",
            )
            staging.mkdir(mode=0o700)
            try:
                with create_private(staging / "owner") as token:
                    token.write(digest.encode())
                candidate = staging / "package"
                candidate.mkdir(mode=0o700)
                copy_original(source, candidate / "original", identity)
                artifacts = candidate / "artifacts"
                artifacts.mkdir(mode=0o700)
                report, expected = validate(candidate / "original", identity, artifacts)
                verify_extracted(artifacts, expected)
                with create_private(candidate / RECEIPT) as receipt:
                    receipt.write(encode(build_receipt(report, revision())))
                sync_tree(staging)
                sync_directory(root)
                candidate.rename(complete)
                sync_directory(root)
            finally:
                if staging.exists():
                    shutil.rmtree(staging)
            result = verified_result(complete, identity, "IMPORTED")
        result["recovered_interrupted_import"] = recovered
        return result
