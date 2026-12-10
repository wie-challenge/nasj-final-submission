"""Read-only SQLite and artifact capture. This module can run inside the MLflow image."""

import argparse
import ctypes
import hashlib
import json
import os
import re
import sqlite3
import stat
import time
from contextlib import closing
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Any
from urllib.parse import unquote

# Watch writes, metadata changes, moves, creates, removals and unmounts.
CHANGE_MASK = (
    0x00002 | 0x00004 | 0x00008 | 0x00040 | 0x00080 | 0x00100 | 0x00200 | 0x00400 | 0x00800
)
MAX_ENTRIES = 20000
MAX_FILE_BYTES = 1 << 30


def require(ok: object, message: str) -> None:
    if not ok:
        raise ValueError(message)


def safe_relative(path: str) -> str:
    require(
        len(path) <= 512
        and all(
            re.fullmatch("[A-Za-z0-9_.-]+", part) and part not in {".", ".."}
            for part in path.split("/")
        ),
        "Unsafe recovery inventory path",
    )
    return path


def file_sha(path: Path) -> tuple[int, str]:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        require(
            stat.S_ISREG(info.st_mode) and info.st_size <= MAX_FILE_BYTES,
            "Nonregular or oversized recovery file",
        )
        sha = hashlib.sha256()
        length = 0
        while chunk := handle.read(1024 * 1024):
            length += len(chunk)
            require(length <= info.st_size, "Recovery source grew during verification")
            sha.update(chunk)
        require(length == info.st_size, "Recovery source shrank during verification")
        return length, sha.hexdigest()


def tree(root: Path) -> tuple[dict[str, tuple[int, str]], list[str], int]:
    require(stat.S_ISDIR(root.lstat().st_mode), "Expected a real recovery directory")
    files: dict[str, tuple[int, str]] = {}
    directories: list[str] = []
    allocated = root.stat().st_blocks * 512

    def traversal_error(error: OSError) -> None:
        raise error

    for base, children, names in os.walk(root, onerror=traversal_error):
        for name in sorted(children + names):
            path = Path(base) / name
            info = path.lstat()
            relative = safe_relative(path.relative_to(root).as_posix())
            require(not name.startswith(".artifact.uploading."), "Artifact upload is in progress")
            require(len(files) + len(directories) < MAX_ENTRIES, "Recovery inventory exceeds bound")
            allocated += info.st_blocks * 512
            if name in children:
                require(stat.S_ISDIR(info.st_mode), "Unsafe directory in recovery inventory")
                directories.append(relative)
            else:
                files[relative] = file_sha(path)
    return files, sorted(directories), allocated


def copy_tree(source: Path, destination: Path, directories: list[str], paths: list[str]) -> None:
    destination.mkdir(mode=0o700)
    for name in sorted(directories, key=lambda item: (item.count("/"), item)):
        (destination / safe_relative(name)).mkdir(mode=0o700)
    for name in paths:
        name = safe_relative(name)
        fd = os.open(source / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as reader:
            info = os.fstat(reader.fileno())
            require(
                stat.S_ISREG(info.st_mode) and info.st_size <= MAX_FILE_BYTES, "Invalid source file"
            )
            out = os.open(
                destination / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
            )
            with os.fdopen(out, "wb") as writer:
                left = info.st_size
                while left:
                    block = reader.read(min(left, 1024 * 1024))
                    require(block, "Recovery source shrank during copy")
                    writer.write(block)
                    left -= len(block)
                require(not reader.read(1), "Recovery source grew during copy")
                writer.flush()
                os.fsync(writer.fileno())


class ArtifactFence:
    """Linux inotify fence for a read-only mounted local volume."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.fd = -1

    def __enter__(self) -> "ArtifactFence":
        libc = ctypes.CDLL(None, use_errno=True)
        self.fd = int(libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC))
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "Cannot start artifact observation")
        try:
            for directory, children, _ in os.walk(self.root, onerror=self._raise_traversal_error):
                require(
                    not any((Path(directory) / child).is_symlink() for child in children),
                    "Unsafe artifact directory",
                )
                if (
                    libc.inotify_add_watch(
                        self.fd, os.fsencode(directory), CHANGE_MASK | 0x01000000 | 0x02000000
                    )
                    < 0
                ):
                    raise OSError(ctypes.get_errno(), "Cannot observe artifact directory")
        except BaseException:
            self.__exit__()
            raise
        return self

    @staticmethod
    def _raise_traversal_error(error: OSError) -> None:
        raise error

    def check(self) -> None:
        try:
            events = os.read(self.fd, 4096)
        except BlockingIOError:
            return
        require(not events, "Artifact changed during capture or observation queue overflowed")

    def __exit__(self, *exc: object) -> None:
        os.close(self.fd)
        self.fd = -1


def read_db(path: Path) -> sqlite3.Connection:
    require(stat.S_ISREG(path.lstat().st_mode), "Invalid SQLite source")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def serialized(value: object) -> str:
    if isinstance(value, bytes):
        return value.hex()
    raise TypeError("Unexpected SQLite value")


def logical_inventory(conn: sqlite3.Connection) -> dict[str, Any]:
    integrity = list(conn.execute("PRAGMA integrity_check"))
    require(integrity == [("ok",)], "SQLite integrity_check failed")
    schema = list(
        conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name")
    )
    tables = {}
    for kind, name, _, _ in schema:
        if kind != "table":
            continue
        columns = list(conn.execute(f"PRAGMA table_info({quote(name)})"))
        require(columns, "Unsupported SQLite table structure")
        order = ",".join(f"{quote(row[1])} COLLATE BINARY" for row in columns)
        sha = hashlib.sha256()
        count = 0
        for row in conn.execute(f"SELECT * FROM {quote(name)} ORDER BY {order}"):
            # Include types so a BLOB and a string containing its hex form remain distinct.
            record = [(type(value).__name__, value) for value in row]
            sha.update(
                (json.dumps(record, default=serialized, separators=(",", ":")) + "\n").encode()
            )
            count += 1
        tables[name] = {"rows": count, "sha256": sha.hexdigest()}
    return {
        "integrity": "ok",
        "schema_sha256": hashlib.sha256(
            json.dumps(schema, separators=(",", ":")).encode()
        ).hexdigest(),
        "tables": tables,
    }


def artifact_prefix(uri: str) -> str:
    require(uri.startswith("mlflow-artifacts:/"), "Artifact URI is not isolated-proxy portable")
    return safe_relative(uri.removeprefix("mlflow-artifacts:/"))


def validate_artifact_uris(conn: sqlite3.Connection, root: Path) -> dict[str, Any]:
    experiments = list(
        conn.execute(
            "SELECT experiment_id,name,artifact_location FROM experiments ORDER BY experiment_id"
        )
    )
    for experiment, _, uri in experiments:
        require(
            artifact_prefix(uri) == str(experiment), "Unexpected experiment artifact destination"
        )
    runs = {}
    for run_id, experiment, uri in conn.execute(
        "SELECT run_uuid,experiment_id,artifact_uri FROM runs"
    ):
        require(
            re.fullmatch("[a-f0-9]{32}", run_id)
            and artifact_prefix(uri) == f"{experiment}/{run_id}/artifacts",
            "Unexpected run artifact destination",
        )
        runs[run_id] = artifact_prefix(uri)
    models = []
    for name, version, source, storage, run_id in conn.execute(
        "SELECT name,version,source,storage_location,run_id FROM model_versions "
        "ORDER BY name,version"
    ):
        prefix = f"runs:/{run_id}/"
        for uri in (source, storage):
            require(
                isinstance(uri, str) and uri.startswith(prefix) and run_id in runs,
                "Model source cannot resolve through the isolated run",
            )
            require(
                (root / runs[run_id] / safe_relative(unquote(uri.removeprefix(prefix)))).exists(),
                "Registered model source artifact is missing",
            )
        models.append([name, version, source, run_id])
    for (uri,) in conn.execute("SELECT artifact_location FROM logged_models"):
        artifact_prefix(uri)
    aliases = list(
        conn.execute("SELECT name,alias,version FROM registered_model_aliases ORDER BY name,alias")
    )
    return {"experiments": experiments, "model_versions": models, "aliases": aliases}


def snapshot(db: Path, artifacts: Path, destination: Path | None = None) -> dict[str, Any]:
    """Accept only an unchanged database and unchanged atomically published artifact tree."""
    with ArtifactFence(artifacts) as fence, closing(read_db(db)) as monitor:
        version = monitor.execute("PRAGMA data_version").fetchone()
        journal = str(monitor.execute("PRAGMA journal_mode").fetchone()[0])
        before = tree(artifacts)
        database = logical_inventory(monitor)
        tables = database["tables"]
        for table in ("secrets", "webhooks", "endpoints"):
            require(
                tables[table]["rows"] == 0, "Source contains excluded sensitive service records"
            )
        require(
            monitor.execute(
                "SELECT count(*) FROM runs WHERE status IN ('RUNNING','SCHEDULED')"
            ).fetchone()[0]
            == 0,
            "Source has active tracking runs",
        )
        metadata = validate_artifact_uris(monitor, artifacts)
        schema_version = str(
            monitor.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        )
        if destination is not None:
            destination.mkdir(mode=0o700)
            copy_db = destination / "mlflow.db"
            with closing(read_db(db)) as src, closing(sqlite3.connect(copy_db)) as out:
                deadline = time.monotonic() + 20

                def guard(status: int, remaining: int, total: int) -> None:
                    require(time.monotonic() < deadline, "SQLite online backup timed out")

                src.backup(out, pages=128, progress=guard, sleep=0.05)
                out.execute("PRAGMA journal_mode=DELETE").fetchone()
                require(
                    logical_inventory(out) == database, "SQLite snapshot changed during capture"
                )
            copy_db.chmod(0o600)
            copy_tree(artifacts, destination / "artifacts", before[1], sorted(before[0]))
            require(tree(destination / "artifacts")[:2] == before[:2], "Artifact copy mismatch")
        require(tree(artifacts) == before, "Source artifact inventory changed")
        # Check the SQLite token before the final event read so both fences overlap.
        require(
            monitor.execute("PRAGMA data_version").fetchone() == version,
            "Source SQLite committed during artifact capture",
        )
        fence.check()
        return {
            "database": database,
            "database_schema_version": schema_version,
            "journal_mode": journal,
            "database_logical_bytes": db.stat().st_size,
            "database_allocated_bytes": db.stat().st_blocks * 512,
            "artifact_files": len(before[0]),
            "artifact_logical_bytes": sum(x[0] for x in before[0].values()),
            "artifact_allocated_bytes": before[2],
            "artifact_inventory_sha256": hashlib.sha256(
                json.dumps(before[:2], sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
            **metadata,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    capture = snapshot(args.database, args.artifacts, args.destination)
    print(json.dumps({**capture, "mlflow_version": package_version("mlflow")}, sort_keys=True))


if __name__ == "__main__":
    main()
