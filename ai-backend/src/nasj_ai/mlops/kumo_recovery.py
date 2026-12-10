"""Private K08 research backup and isolated MLflow restore."""

import argparse
import fcntl
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from urllib.parse import quote, urlsplit
from uuid import uuid4

from mlflow.entities import ViewType
from pydantic import AwareDatetime, ConfigDict, Field, ValidationError, model_validator

from nasj_ai.mlops.kumo_qualification import (
    DEFAULT_DECISIONS,
    DESCRIPTOR_ID,
    DESCRIPTOR_SHA,
    POLICY_ID,
)
from nasj_ai.mlops.kumo_qualification import (
    FILENAME as DECISION_FILE,
)
from nasj_ai.mlops.recovery_snapshot import (
    copy_tree,
    file_sha,
    logical_inventory,
    read_db,
    safe_relative,
    tree,
    validate_artifact_uris,
)
from nasj_ai.mlops.restore_check import compare_snapshots, snapshot_store
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.research.archive import JSON_LIMIT, Rejected, create_private, parse_json, require
from nasj_ai.research.kumo_catalog import BATCH, CANDIDATE, VERSION
from nasj_ai.research.kumo_catalog_cli import DEFAULT_CATALOG
from nasj_ai.research.kumo_catalog_cli import FILENAME as CATALOG_FILE
from nasj_ai.research.kumo_history import RECEIPT_ID, RECEIPT_SHA, digest
from nasj_ai.research.kumo_mlflow import DEFAULT_PACKAGE, TRACKING_URI, loopback
from nasj_ai.research.kumo_package import ARCHIVE, CHECKPOINT, FROZEN, THRESHOLDS, open_regular
from nasj_ai.research.kumo_store import encode, private, revision, storage_path, sync_directory
from nasj_ai.schemas.common import StrictModel

REPO = Path(__file__).resolve().parents[3]
HELPER = Path(__file__).with_name("recovery_snapshot.py")
DOCKER = ("docker", "--host", "unix:///var/run/docker.sock")
DEFAULT_BACKUPS = DEFAULT_PACKAGE.parents[2] / "backups"
DB_VOLUME = "nasj-mlflow_mlflow-db"
ARTIFACT_VOLUME = "nasj-mlflow_mlflow-artifacts"
MANIFEST = "backup-manifest.json"
MARKER = "COMPLETE"
DECISION_ID = "f7eaeed2117bbd1b7215a025fd572d42f9e415cddfbf792a4f19e985724bba6b"
DECISION_SHA = "a64d98c31700575da4a56e2a46d3684727cc38a35f8c3fb443a8c4d8d323ccc0"
VIEW = "4572025505aaa270f5e84de6015f7d0358999db0986560ac90d78a8918085a0a"
CANONICAL_RUN = "04d2025ade094f3a9a07b7f003db02b4"
SNAPSHOT_METHOD = "sqlite_online_backup_with_inotify_and_data_version_fence"
MANIFEST_LIMIT = 4 * 1024 * 1024
RESERVE = 64 * 1024 * 1024
Sha = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
NonNegative = Annotated[int, Field(ge=0)]


class RecoveryModel(StrictModel):
    model_config = ConfigDict(strict=True)


class FileRecord(RecoveryModel):
    size: NonNegative
    sha256: Sha


class ResearchIdentity(RecoveryModel):
    archive_sha256: Sha
    checkpoint_sha256: Sha
    thresholds_sha256: Sha
    receipt_identity: Sha
    receipt_sha256: Sha
    historical_batch_identity: Sha
    descriptor_identity: Sha
    descriptor_sha256: Sha
    decision_identity: Sha
    decision_sha256: Sha
    evidence_view_identity: Sha


RESEARCH = ResearchIdentity(
    archive_sha256=FROZEN.hashes[ARCHIVE],
    checkpoint_sha256=FROZEN.checkpoint,
    thresholds_sha256=FROZEN.thresholds,
    receipt_identity=RECEIPT_ID,
    receipt_sha256=RECEIPT_SHA,
    historical_batch_identity=BATCH,
    descriptor_identity=DESCRIPTOR_ID,
    descriptor_sha256=DESCRIPTOR_SHA,
    decision_identity=DECISION_ID,
    decision_sha256=DECISION_SHA,
    evidence_view_identity=VIEW,
)


class Table(RecoveryModel):
    rows: NonNegative
    sha256: Sha


class Database(RecoveryModel):
    integrity: Literal["ok"]
    schema_sha256: Sha
    tables: Annotated[dict[str, Table], Field(min_length=1)]


class Snapshot(RecoveryModel):
    database: Database
    database_schema_version: Annotated[str, Field(pattern=r"^[a-f0-9]{12}$")]
    journal_mode: Literal["delete", "wal", "truncate", "persist"]
    database_logical_bytes: NonNegative
    database_allocated_bytes: NonNegative
    artifact_logical_bytes: NonNegative
    artifact_allocated_bytes: NonNegative
    artifact_files: NonNegative
    artifact_inventory_sha256: Sha
    experiments: tuple[tuple[int, str, str], ...]
    model_versions: tuple[tuple[str, int, str, str], ...]
    aliases: tuple[tuple[str, str, int], ...]
    mlflow_version: Literal["3.18.0"]


class Source(RecoveryModel):
    tracking_uri: str
    container_id: Sha
    image_id: Annotated[str, Field(pattern=r"^sha256:[a-f0-9]{64}$")]
    infrastructure_sha256: Sha
    dependency_lock_sha256: Sha
    git_head: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]


class BackupManifest(RecoveryModel):
    schema_version: Literal["nasj.private-research-backup/1"]
    backup_identity: Sha
    created_at: AwareDatetime
    classification: Literal["private_research_only"]
    consistency: Literal["sqlite_online_backup_with_inotify_and_data_version_fence"]
    research: ResearchIdentity
    source: Source
    snapshot: Snapshot
    files: dict[str, FileRecord]
    directories: tuple[str, ...]
    total_files: NonNegative
    total_logical_bytes: NonNegative
    database_snapshot_sha256: Sha
    implementation_sha256: Sha
    limitations: Annotated[tuple[str, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def inventory_matches(self) -> Self:
        require(self.research == RESEARCH, "Unexpected frozen recovery identities")
        require(
            self.total_files == len(self.files)
            and self.total_logical_bytes == sum(f.size for f in self.files.values()),
            "Backup totals disagree with manifest inventory",
        )
        dirs = set(self.directories)
        require(
            len(dirs) == len(self.directories) and dirs.isdisjoint(self.files), "Duplicate path"
        )
        for path in (*self.files, *self.directories):
            safe_relative(path)
            require(
                path.startswith(("research/", "mlflow/")) or path in ("research", "mlflow"),
                "Inventory path outside recovery roots",
            )
            require(
                all(part.as_posix() in dirs for part in Path(path).parents if part != Path(".")),
                "Missing inventory parent",
            )
        require(
            "mlflow/mlflow.db" in self.files
            and self.files["mlflow/mlflow.db"].sha256 == self.database_snapshot_sha256,
            "Database snapshot hash differs",
        )
        require(
            digest(encode(self.model_dump(mode="json", exclude={"backup_identity"})))
            == self.backup_identity,
            "Backup identity mismatch",
        )
        return self


def external_command(*args: str, timeout: int = 90) -> str:
    return subprocess.run(
        args, text=True, capture_output=True, check=True, timeout=timeout
    ).stdout.strip()


def docker(*args: str, timeout: int = 90) -> str:
    return external_command(*DOCKER, *args, timeout=timeout)


def port(uri: str) -> int:
    parsed = urlsplit(uri)
    require(
        parsed.port is not None
        and 1024 <= parsed.port <= 65535
        and uri == f"http://127.0.0.1:{parsed.port}",
        "Use an explicit IPv4 loopback URI",
        "SECURITY_REJECTION",
    )
    assert parsed.port is not None
    return parsed.port


def source_environment(container: str, uri: str) -> Source:
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]+", container), "Invalid source container")
    output = docker(
        "inspect",
        "--format",
        "{{json .State.Running}}\n{{.Id}}\n{{.Image}}\n{{json .Mounts}}\n"
        "{{json .NetworkSettings.Ports}}\n{{json .Config.Cmd}}",
        container,
    ).splitlines()
    running, cid, image, mounts, ports, command = output
    require(
        running == "true"
        and json.loads(ports)["5000/tcp"] == [{"HostIp": "127.0.0.1", "HostPort": str(port(uri))}],
        "Unexpected live tracking binding",
    )
    require(
        {(m["Destination"], m["Name"]) for m in json.loads(mounts)}
        == {("/mlflow/db", DB_VOLUME), ("/mlflow/artifacts", ARTIFACT_VOLUME)},
        "Unexpected live storage mounts",
    )
    args = json.loads(command)
    require(
        args[:2] == ["mlflow", "server"]
        and all(
            args[args.index(key) + 1] == value
            for key, value in {
                "--backend-store-uri": "sqlite:////mlflow/db/mlflow.db",
                "--default-artifact-root": "mlflow-artifacts:/",
                "--artifacts-destination": "/mlflow/artifacts",
            }.items()
        ),
        "Unexpected live storage configuration",
    )
    infrastructure = {
        name: file_sha(REPO / "infrastructure/mlflow" / name)[1]
        for name in ("compose.yaml", "Dockerfile")
    }
    return Source(
        tracking_uri=uri,
        container_id=cid,
        image_id=image,
        infrastructure_sha256=digest(encode({"files": infrastructure, "live_startup": args})),
        dependency_lock_sha256=file_sha(REPO / "uv.lock")[1],
        git_head=revision(),
    )


def capture(source: Source, stage: Path | None = None) -> Snapshot:
    args = [
        "run",
        "--rm",
        "--pull",
        "never",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "-v",
        f"{DB_VOLUME}:/source/db:ro",
        "-v",
        f"{ARTIFACT_VOLUME}:/source/artifacts:ro",
        "-v",
        f"{HELPER}:/recovery_snapshot.py:ro",
    ]
    if stage is not None:
        args += ["--mount", f"type=bind,source={stage},target=/output"]
    args += [
        "--entrypoint",
        "python",
        source.image_id,
        "/recovery_snapshot.py",
        "--database",
        "/source/db/mlflow.db",
        "--artifacts",
        "/source/artifacts",
    ]
    if stage is not None:
        args += ["--destination", "/output/mlflow"]
    return Snapshot.model_validate_json(docker(*args))


def scoped_paths(package: Path, catalog: Path, decisions: Path) -> dict[str, Path]:
    package = storage_path(package)
    catalog = storage_path(catalog)
    decisions = storage_path(decisions)
    return {
        f"packages/sha256/{FROZEN.hashes[ARCHIVE]}": package,
        f"catalog/{CANDIDATE}/{VERSION}/{CATALOG_FILE}": catalog
        / CANDIDATE
        / VERSION
        / CATALOG_FILE,
        f"qualification/{CANDIDATE}/{POLICY_ID}/{DECISION_FILE}": decisions
        / CANDIDATE
        / POLICY_ID
        / DECISION_FILE,
    }


def capture_research(paths: dict[str, Path], root: Path | None = None) -> dict[str, Any]:
    reports: dict[str, Any] = {}
    for rel, source in paths.items():
        if rel.startswith("packages/"):
            private(source, directory=True)
            inventory = tree(source)
            reports[rel] = inventory
            if root is not None:
                target = root / rel
                storage_path(target.parent, create=True)
                copy_tree(source, target, inventory[1], sorted(inventory[0]))
                require(tree(target)[:2] == inventory[:2], "Research package changed during copy")
        else:
            allocated = private(source, directory=False).st_blocks * 512
            info = file_sha(source)
            reports[rel] = {".": info, "allocated_bytes": allocated}
            if root is not None:
                target = root / rel
                storage_path(target.parent, create=True)
                with create_private(target) as out:
                    with open_regular(source) as reader:
                        raw = reader.read(JSON_LIMIT + 1)
                    require(
                        len(raw) == info[0] and digest(raw) == info[1], "Research metadata changed"
                    )
                    out.write(raw)
    return reports


def verify_lineage(package: Path, catalog: Path, decisions: Path, uri: str) -> dict[str, Any]:
    port(uri)
    common = ("--package", str(package))
    track = ("--tracking-uri", uri)
    commands = (
        ("nasj_ai.research.kumo_import", ("verify", "--storage", str(package.parent), "--json")),
        ("nasj_ai.research.kumo_mlflow", ("verify", *common, *track, "--json")),
        (
            "nasj_ai.research.kumo_catalog_cli",
            ("verify", *common, "--storage", str(catalog), *track, "--json"),
        ),
        (
            "nasj_ai.mlops.kumo_qualification",
            (
                "verify",
                *common,
                "--catalog",
                str(catalog),
                "--storage",
                str(decisions),
                *track,
                "--json",
            ),
        ),
        ("nasj_ai.wellness.offline_physiology.audit", (*common, "--catalog", str(catalog))),
        (
            "nasj_ai.wellness.offline_physiology.baseline_audit",
            (*common, "--catalog", str(catalog), *track),
        ),
    )
    k02, k03, k04, k05, k06, k07 = [
        json.loads(external_command(sys.executable, "-m", module, *args, timeout=180))
        for module, args in commands
    ]
    require(
        k02["status"] == "VERIFIED"
        and k02["receipt_identity"] == RECEIPT_ID
        and k02["receipt_sha256"] == RECEIPT_SHA,
        "K02 verification differs",
    )
    require(
        k03["status"] == "VERIFIED"
        and k03["batch_identity"] == BATCH
        and k03["experiment_id"] == "5"
        and len(k03["runs"]) == 20
        and k03["runs"]["kumo_finetuned_epoch_4"] == CANONICAL_RUN
        and sum(r["metric_points"] for r in k03["inventory"].values()) == 2478
        and sum(r["parameters"] for r in k03["inventory"].values()) == 138,
        "K03 verification differs",
    )
    require(
        k04["status"] == "VERIFIED"
        and k04["descriptor_identity"] == DESCRIPTOR_ID
        and k04["descriptor_sha256"] == DESCRIPTOR_SHA
        and k04["registration_status"] == "EXECUTABLE_MODEL_REGISTRATION_DEFERRED",
        "K04 verification differs",
    )
    require(
        k05["status"] == "VERIFIED"
        and k05["decision_identity"] == DECISION_ID
        and k05["sha256"] == DECISION_SHA
        and k05["production_eligibility"] == "PRODUCTION_ACTIVATION_DENIED",
        "K05 verification differs",
    )
    require(
        k06["status"] == "ARCHIVED_CONTRACT_VERIFIED"
        and k06["frozen_preprocessing"]["checkpoint_sha256"] == FROZEN.checkpoint
        and k06["frozen_preprocessing"]["thresholds_sha256"] == FROZEN.thresholds,
        "K06 verification differs",
    )
    require(
        k07["status"] == "BASELINE_EVIDENCE_VERIFIED" and k07["view_identity"] == VIEW,
        "K07 verification differs",
    )
    return {
        "k02": k02["verification"],
        "k03_runs": k03["runs"],
        "k04": k04["descriptor_identity"],
        "k05": k05["decision_identity"],
        "k06": k06["status"],
        "k07": k07["view_identity"],
    }


def fsync_tree(root: Path) -> None:
    for current, _, names in os.walk(root, topdown=False):
        for name in names:
            path = Path(current) / name
            with path.open("rb") as handle:
                os.fsync(handle.fileno())
        sync_directory(Path(current))


@contextmanager
def staging(parent: Path, key: str) -> Iterator[Path]:
    private(parent, directory=True)
    marker = ".recovery-owner"
    lock = parent / f".{key}.lock"
    stage = parent / f".{key}.stage"
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "r+b") as handle:
        private(lock, directory=False)
        fcntl.flock(handle, fcntl.LOCK_EX)
        if stage.exists() or stage.is_symlink():
            private(stage, directory=True)
            if any(stage.iterdir()):
                private(stage / marker, directory=False)
                require(
                    (stage / marker).read_bytes() == key.encode(), "Unrecognized interrupted stage"
                )
            shutil.rmtree(stage)
        stage.mkdir(mode=0o700)
        try:
            with create_private(stage / marker) as owner:
                owner.write(key.encode())
            payload = stage / "payload"
            payload.mkdir(mode=0o700)
            yield payload
        finally:
            shutil.rmtree(stage)


def implementation() -> str:
    files = [Path(__file__), HELPER, HELPER.with_name("restore_check.py")]
    return digest(encode({p.name: file_sha(p)[1] for p in files}))


def manifest_for(stage: Path, source: Source, captured: Snapshot) -> BackupManifest:
    files, directories, _ = tree(stage)
    data = {
        "schema_version": "nasj.private-research-backup/1",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "classification": "private_research_only",
        "consistency": SNAPSHOT_METHOD,
        "research": RESEARCH.model_dump(mode="json"),
        "source": source.model_dump(mode="json"),
        "snapshot": captured.model_dump(mode="json"),
        "files": {name: {"size": size, "sha256": sha} for name, (size, sha) in files.items()},
        "directories": directories,
        "total_files": len(files),
        "total_logical_bytes": sum(size for size, _ in files.values()),
        "database_snapshot_sha256": files["mlflow/mlflow.db"][1],
        "implementation_sha256": implementation(),
        "limitations": [
            "Same-disk copy cannot protect against physical disk failure.",
            "Local recovery drill only; no runtime or offsite recovery qualification.",
        ],
    }
    return BackupManifest.model_validate_json(
        encode(data | {"backup_identity": digest(encode(data))})
    )


def verify_backup(path: Path, expected_sha256: str | None = None) -> tuple[BackupManifest, str]:
    private(path, directory=True)
    private(path / MANIFEST, directory=False)
    with open_regular(path / MANIFEST) as handle:
        raw = handle.read(MANIFEST_LIMIT + 1)
    require(len(raw) <= MANIFEST_LIMIT, "Oversized backup manifest")
    parse_json(raw)  # Reject duplicate keys before typed validation.
    manifest = BackupManifest.model_validate_json(raw)
    manifest_sha = digest(raw)
    require(
        expected_sha256 is None or manifest_sha == expected_sha256, "Trusted manifest hash mismatch"
    )
    private(path / MARKER, directory=False)
    with open_regular(path / MARKER) as handle:
        require(
            handle.read(66) == (manifest_sha + "\n").encode(),
            "Missing or invalid completion marker",
        )
    inventory, directories, _ = tree(path)
    del inventory[MANIFEST], inventory[MARKER]
    require(
        inventory == {name: (row.size, row.sha256) for name, row in manifest.files.items()}
        and tuple(directories) == manifest.directories,
        "Backup inventory mismatch",
    )
    for name in manifest.files:
        private(path / name, directory=False)
    for name in manifest.directories:
        private(path / name, directory=True)
    scope = scoped_paths(
        path / "research/packages/sha256" / RESEARCH.archive_sha256,
        path / "research/catalog",
        path / "research/qualification",
    )
    package, descriptor, decision = scope.values()
    for target, sha in (
        (package / "receipt.json", RESEARCH.receipt_sha256),
        (package / "original" / ARCHIVE, RESEARCH.archive_sha256),
        (package / "artifacts" / CHECKPOINT, RESEARCH.checkpoint_sha256),
        (package / "artifacts" / THRESHOLDS, RESEARCH.thresholds_sha256),
        (descriptor, RESEARCH.descriptor_sha256),
        (decision, RESEARCH.decision_sha256),
    ):
        require(
            manifest.files[target.relative_to(path).as_posix()].sha256 == sha,
            "Recovered frozen identity mismatch",
        )
    verify_store(path, manifest)
    return manifest, manifest_sha


def verify_store(path: Path, manifest: BackupManifest) -> None:
    mlflow = path / "mlflow"
    with closing(read_db(mlflow / "mlflow.db")) as connection:
        require(
            logical_inventory(connection) == manifest.snapshot.database.model_dump(),
            "Complete SQLite inventory differs",
        )
        validate_artifact_uris(connection, mlflow / "artifacts")
    files, directories, _ = tree(mlflow / "artifacts")
    expected = {
        name.removeprefix("mlflow/artifacts/"): (row.size, row.sha256)
        for name, row in manifest.files.items()
        if name.startswith("mlflow/artifacts/")
    }
    inventory_sha = hashlib.sha256(
        json.dumps((files, directories), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    require(
        files == expected and inventory_sha == manifest.snapshot.artifact_inventory_sha256,
        "MLflow artifact inventory differs",
    )


def source_totals(research: dict[str, Any], snapshot: Snapshot) -> dict[str, Any]:
    records = []
    for path, data in research.items():
        if path.startswith("packages/"):
            files, directories, allocated = data
            sizes = [row[0] for row in files.values()]
            records.append(
                (
                    path,
                    len(sizes),
                    sum(sizes),
                    allocated,
                    sum((size + 4095) // 4096 * 4096 for size in sizes),
                    len(directories) + 12,
                )
            )
        else:
            size = data["."][0]
            records.append(
                (path, 1, size, data["allocated_bytes"], (size + 4095) // 4096 * 4096, 6)
            )
    for path, n, size, allocated, count_dirs in (
        (
            "mlflow/mlflow.db",
            1,
            snapshot.database_logical_bytes,
            snapshot.database_allocated_bytes,
            2,
        ),
        (
            "mlflow/artifacts",
            snapshot.artifact_files,
            snapshot.artifact_logical_bytes,
            snapshot.artifact_allocated_bytes,
            snapshot.artifact_files,
        ),
    ):
        records.append((path, n, size, allocated, size + n * 4096, count_dirs))
    return {
        "source_sizes": {
            rel: {"files": n, "logical_bytes": size, "allocated_bytes": allocated}
            for rel, n, size, allocated, _, _ in records
        },
        "estimated_copy_bytes": sum(
            max(allocated, rounded + directories * 4096)
            for _, _, _, allocated, rounded, directories in records
        )
        + RESERVE,
    }


def capacity(destinations: list[tuple[Path, int]]) -> dict[str, Any]:
    groups: dict[int, dict[str, Any]] = {}
    for location, size in destinations:
        path = storage_path(location)
        existing = next(parent for parent in (path, *path.parents) if parent.exists())
        statv = os.statvfs(existing)
        dev = existing.stat().st_dev
        item = groups.setdefault(
            dev,
            {
                "available_bytes": statv.f_bavail * statv.f_frsize,
                "required_bytes": 0,
                "destinations": [],
            },
        )
        item["required_bytes"] += size
        item["destinations"].append(str(path))
    require(
        all(item["available_bytes"] >= item["required_bytes"] for item in groups.values()),
        "Insufficient disk space for separate staging and restored copies",
        "INSUFFICIENT_STORAGE",
    )
    return {str(device): group for device, group in groups.items()}


def separate(location: Path, sources: list[Path]) -> Path:
    safe = storage_path(location)
    require(
        not any(
            safe.is_relative_to(path.resolve()) or path.resolve().is_relative_to(safe)
            for path in sources
        ),
        "Recovery destination intersects a source root",
        "SECURITY_REJECTION",
    )
    return safe


def preflight(args: argparse.Namespace) -> tuple[Source, Snapshot, dict[str, Any], dict[str, Any]]:
    source = source_environment(args.source_container, args.source_uri)
    paths = scoped_paths(args.package, args.catalog, args.decisions)
    research = capture_research(paths)
    snapshot = capture(source)
    totals = source_totals(research, snapshot)
    backup = separate(args.backup_dir, [args.package.parent.parent, args.catalog, args.decisions])
    destinations = [(backup, totals["estimated_copy_bytes"])]
    if args.restore_dir:
        restored = separate(
            args.restore_dir, [backup, args.package.parent.parent, args.catalog, args.decisions]
        )
        destinations.append((restored, totals["estimated_copy_bytes"]))
    totals["filesystem_capacity"] = capacity(destinations)
    return source, snapshot, research, totals


def stable_capture(left: Snapshot, right: Snapshot) -> bool:
    # File allocation can vary after checkpointing; persistent contents must still match.
    excluded = {"journal_mode", "database_allocated_bytes", "database_logical_bytes"}
    return left.model_dump(exclude=excluded) == right.model_dump(exclude=excluded)


def backup(args: argparse.Namespace) -> dict[str, Any]:
    began = time.monotonic()
    verify_lineage(args.package, args.catalog, args.decisions, args.source_uri)
    source, snapshot, research, totals = preflight(args)
    root = storage_path(args.backup_dir, create=True)
    with staging(root, "k08-backup") as stage:
        paths = scoped_paths(args.package, args.catalog, args.decisions)
        require(
            capture_research(paths, stage / "research") == research,
            "Private source changed between inspections",
        )
        captured = capture(source, stage)
        require(stable_capture(snapshot, captured), "Live MLflow changed after preflight")
        require(
            source_environment(args.source_container, args.source_uri) == source,
            "Live service identity changed during backup",
        )
        require(
            capture_research(paths) == research, "Private research source changed during backup"
        )
        manifest = manifest_for(stage, source, captured)
        with create_private(stage / MANIFEST) as handle:
            raw = encode(manifest.model_dump(mode="json"))
            handle.write(raw)
        with create_private(stage / MARKER) as handle:
            handle.write((digest(raw) + "\n").encode())
        fsync_tree(stage)
        verify_backup(stage)
        target = root / manifest.backup_identity
        require(not target.exists() and not target.is_symlink(), "Backup identity already exists")
        stage.rename(target)
        sync_directory(root)
    _, _, allocated = tree(target)
    return {
        "status": "BACKUP_VERIFIED",
        "backup": str(target),
        "backup_identity": manifest.backup_identity,
        "manifest_sha256": digest(raw),
        "files": manifest.total_files,
        "logical_bytes": manifest.total_logical_bytes,
        "allocated_bytes": allocated,
        "elapsed_seconds": round(time.monotonic() - began, 3),
        "preflight": totals,
        "source_inventory": captured.model_dump(mode="json"),
    }


@contextmanager
def isolated_mlflow(restored: Path, manifest: BackupManifest, uri: str) -> Iterator[None]:
    host_port = port(uri)
    require(
        uri != manifest.source.tracking_uri, "Restored URI matches live URI", "SECURITY_REJECTION"
    )
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", host_port))
        except OSError as exc:
            raise Rejected(
                "Restored loopback port is already in use", "SECURITY_REJECTION"
            ) from exc
    name = "nasj-k08-restore-" + uuid4().hex
    container = docker(
        "run",
        "--rm",
        "--pull",
        "never",
        "--detach",
        "--name",
        name,
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=96m",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--publish",
        f"127.0.0.1:{host_port}:5000",
        "--mount",
        f"type=bind,source={restored / 'mlflow'},target=/isolated",
        "--entrypoint",
        "mlflow",
        manifest.source.image_id,
        "server",
        "--backend-store-uri",
        "sqlite:////isolated/mlflow.db",
        "--default-artifact-root",
        "mlflow-artifacts:/",
        "--artifacts-destination",
        "/isolated/artifacts",
        "--serve-artifacts",
        "--host",
        "0.0.0.0",
        "--port",
        "5000",
        "--allowed-hosts",
        f"localhost:5000,127.0.0.1:5000,127.0.0.1:{host_port}",
    )
    try:
        require(re.fullmatch(r"[a-f0-9]{64}", container), "Invalid temporary container identity")
        mounts = json.loads(docker("inspect", "--format", "{{json .Mounts}}", container))
        require(
            all(
                m["Type"] == "tmpfs"
                or (
                    m["Type"] == "bind"
                    and m["Source"] == str(restored / "mlflow")
                    and m["Destination"] == "/isolated"
                )
                for m in mounts
            )
            and sum(m["Type"] == "bind" for m in mounts) == 1,
            "Restoration container has an unexpected source mount",
        )
        for _ in range(60):
            try:
                with closing(http.client.HTTPConnection("127.0.0.1", host_port, timeout=2)) as conn:
                    conn.request("GET", "/health")
                    response = conn.getresponse()
                    if response.status == 200:
                        break
            except OSError:
                pass
            time.sleep(0.5)
        else:
            raise RuntimeError("Isolated tracking service never became healthy")
        yield
    finally:
        # This exact ID was returned by this invocation's docker run.
        if re.fullmatch(r"[a-f0-9]{64}", container):
            docker("stop", "--time", "5", container, timeout=20)


def verify_proxy(manifest: BackupManifest, uri: str) -> int:
    checked = 0
    with closing(http.client.HTTPConnection("127.0.0.1", port(uri), timeout=10)) as conn:
        for name, row in manifest.files.items():
            if not name.startswith("mlflow/artifacts/"):
                continue
            relative = name.removeprefix("mlflow/artifacts/")
            conn.request("GET", "/api/2.0/mlflow-artifacts/artifacts/" + quote(relative))
            response = conn.getresponse()
            require(response.status == 200, "Restored artifact proxy could not serve a backup file")
            sha = hashlib.sha256()
            count = 0
            while block := response.read(min(1024 * 1024, row.size - count + 1)):
                count += len(block)
                require(count <= row.size, "Restored artifact exceeds manifest size")
                sha.update(block)
            require(
                count == row.size and sha.hexdigest() == row.sha256,
                "Restored proxy content differs from verified backup",
            )
            checked += 1
    require(checked == manifest.snapshot.artifact_files, "Incomplete restored proxy verification")
    return checked


def verify_tracking_inventory(manifest: BackupManifest, uri: str) -> None:
    tracker = ExperimentTracker(uri)
    client = tracker.client
    experiments = client.search_experiments(view_type=ViewType.ALL, max_results=1000)
    require(not experiments.token, "Experiment inventory exceeds verification bound")
    actual = sorted((int(e.experiment_id), e.name, e.artifact_location) for e in experiments)
    require(
        tuple(actual) == manifest.snapshot.experiments, "Restored API experiment identity mismatch"
    )
    runs = client.search_runs(
        [e.experiment_id for e in experiments], run_view_type=ViewType.ALL, max_results=1000
    )
    require(
        not runs.token and len(runs) == manifest.snapshot.database.tables["runs"].rows,
        "Restored API run inventory mismatch",
    )
    models = client.search_registered_models(max_results=1000)
    versions = client.search_model_versions(max_results=1000)
    require(
        not models.token
        and len(models) == manifest.snapshot.database.tables["registered_models"].rows
        and not versions.token,
        "Restored registry inventory differs",
    )
    require(
        tuple(sorted((m.name, int(m.version), m.source, m.run_id) for m in versions))
        == manifest.snapshot.model_versions,
        "Restored model version or source differs",
    )
    aliases = tuple(
        sorted(
            (model.name, alias, int(version))
            for model in models
            for alias, version in model.aliases.items()
        )
    )
    require(aliases == manifest.snapshot.aliases, "Restored aliases differ")
    for model, alias, version in aliases:
        require(
            int(client.get_model_version_by_alias(model, alias).version) == version,
            "Restored alias did not resolve",
        )


def verify_restored(
    backup_path: Path, restored: Path, uri: str, manifest: BackupManifest
) -> dict[str, Any]:
    paths = scoped_paths(
        restored / "research/packages/sha256" / RESEARCH.archive_sha256,
        restored / "research/catalog",
        restored / "research/qualification",
    )
    before, directories, _ = tree(restored)
    expected = {name: (record.size, record.sha256) for name, record in manifest.files.items()}
    require(
        before.keys() == expected.keys()
        and tuple(directories) == manifest.directories
        and all(
            before[name] == value for name, value in expected.items() if name != "mlflow/mlflow.db"
        ),
        "Restored file inventory differs",
    )
    verify_store(restored, manifest)
    before_db = snapshot_store(backup_path / "mlflow/mlflow.db", backup_path / "mlflow/artifacts")
    with isolated_mlflow(restored, manifest, uri):
        artifacts_checked = verify_proxy(manifest, uri)
        verify_tracking_inventory(manifest, uri)
        package = next(iter(paths.values()))
        lineage = verify_lineage(
            package, restored / "research/catalog", restored / "research/qualification", uri
        )
    verify_store(restored, manifest)
    restored_db = snapshot_store(restored / "mlflow/mlflow.db", restored / "mlflow/artifacts")
    require(not compare_snapshots(before_db, restored_db), "Restored M03 store comparison failed")
    return {
        "status": "LOCAL_RESEARCH_RECOVERY_VERIFIED",
        "tracking_uri": uri,
        "restored": str(restored),
        "backup_identity": manifest.backup_identity,
        "database_integrity": "ok",
        "proxy_files_verified": artifacts_checked,
        "snapshot": manifest.snapshot.model_dump(mode="json"),
        "lineage": lineage,
        "temporary_service_stopped": True,
    }


def restore(args: argparse.Namespace, *, existing: bool) -> dict[str, Any]:
    began = time.monotonic()
    backup_path = storage_path(args.backup_dir)
    manifest, sha = verify_backup(backup_path, args.expected_manifest_sha256)
    require(args.restore_dir and args.restored_uri, "--restore-dir and --restored-uri are required")
    require(
        port(args.restored_uri) != port(manifest.source.tracking_uri),
        "Restored and source ports must differ",
        "SECURITY_REJECTION",
    )
    restored = separate(
        args.restore_dir, [backup_path, args.package.parent.parent, args.catalog, args.decisions]
    )
    if not existing:
        require(
            not restored.exists() and not restored.is_symlink(),
            "Restoration destination already exists",
            "SECURITY_REJECTION",
        )
        cap = capacity(
            [
                (
                    restored,
                    manifest.total_logical_bytes
                    + (manifest.total_files + len(manifest.directories)) * 4096
                    + RESERVE,
                )
            ]
        )
        parent = storage_path(restored.parent, create=True)
        key = "k08-restore-" + digest(str(restored).encode())[:16]
        with staging(parent, key) as stage:
            target = stage / "restored"
            copy_tree(backup_path, target, list(manifest.directories), sorted(manifest.files))
            restoration_files, _, _ = tree(target)
            require(
                restoration_files
                == {name: (file.size, file.sha256) for name, file in manifest.files.items()},
                "Restoration copy differs from backup",
            )
            verify_store(target, manifest)
            fsync_tree(target)
            require(
                not restored.exists() and not restored.is_symlink(),
                "Restoration destination appeared during copy",
                "SECURITY_REJECTION",
            )
            target.rename(restored)
            sync_directory(parent)
    else:
        cap = {}
    report = verify_restored(backup_path, restored, args.restored_uri, manifest)
    files, _, allocated = tree(restored)
    return {
        **report,
        "manifest_sha256": sha,
        "allocated_bytes": allocated,
        "logical_bytes": sum(size for size, _ in files.values()),
        "filesystem_capacity": cap,
        "elapsed_seconds": round(time.monotonic() - began, 3),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation", choices=("plan", "backup", "verify", "restore", "verify-restored", "status")
    )
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--decisions", type=Path, default=DEFAULT_DECISIONS)
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUPS)
    parser.add_argument("--restore-dir", type=Path)
    parser.add_argument("--source-container", default="nasj-mlflow-mlflow-1")
    parser.add_argument("--source-uri", default=TRACKING_URI)
    parser.add_argument("--restored-uri")
    parser.add_argument("--expected-manifest-sha256")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true", help="Structured JSON is always emitted")
    args = parser.parse_args(argv)
    os.umask(0o077)
    os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"
    os.environ["MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR"] = "false"
    loopback(TRACKING_URI)
    try:
        result: dict[str, Any]
        operation = args.operation
        if args.dry_run and operation == "backup":
            operation = "plan"
        if args.dry_run and operation == "restore":
            manifest, sha = verify_backup(
                storage_path(args.backup_dir), args.expected_manifest_sha256
            )
            require(args.restore_dir and args.restored_uri, "Restore plans require paths and URI")
            require(
                port(args.restored_uri) != port(manifest.source.tracking_uri),
                "Restored and source ports must differ",
                "SECURITY_REJECTION",
            )
            planned = separate(
                args.restore_dir,
                [args.backup_dir, args.package.parent.parent, args.catalog, args.decisions],
            )
            require(
                not planned.exists(), "Restoration destination already exists", "SECURITY_REJECTION"
            )
            result = {
                "status": "RESTORE_PLANNED",
                "manifest_sha256": sha,
                "backup_identity": manifest.backup_identity,
                "capacity": capacity(
                    [
                        (
                            planned,
                            manifest.total_logical_bytes
                            + (len(manifest.files) + len(manifest.directories)) * 4096
                            + RESERVE,
                        )
                    ]
                ),
            }
        elif operation == "plan":
            source, snapshot, _, totals = preflight(args)
            result = {
                "status": "BACKUP_PLANNED",
                **totals,
                "source": source.model_dump(mode="json"),
                "source_inventory": snapshot.model_dump(mode="json"),
            }
        elif operation == "backup":
            result = backup(args)
        elif operation in {"restore", "verify-restored"} and not args.dry_run:
            result = restore(args, existing=operation == "verify-restored")
        elif operation in {"verify", "status"}:
            manifest, sha = verify_backup(
                storage_path(args.backup_dir), args.expected_manifest_sha256
            )
            result = {
                "status": "BACKUP_VERIFIED",
                "backup_identity": manifest.backup_identity,
                "manifest_sha256": sha,
                "logical_bytes": manifest.total_logical_bytes,
                "files": manifest.total_files,
            }
        else:
            parser.error("Invalid dry-run operation")
    except Rejected as exc:
        print(json.dumps({"status": exc.code, "error": str(exc)}), file=sys.stderr)
        return {"SECURITY_REJECTION": 4, "INSUFFICIENT_STORAGE": 5}.get(exc.code, 3)
    except (ValueError, ValidationError, KeyError, TypeError):
        print('{"status":"INVALID_OR_INCONSISTENT_RECOVERY_EVIDENCE"}', file=sys.stderr)
        return 3
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        # Child stderr may include sensitive paths or data. Preserve it outside public logs.
        print(
            json.dumps({"status": "RECOVERY_OPERATION_FAILED", "error_type": type(exc).__name__}),
            file=sys.stderr,
        )
        return 6
    print(encode(result).decode().rstrip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
