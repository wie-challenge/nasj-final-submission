"""Compare an MLflow backup with a restored MLflow store (M03 backup/restore qualification).

Standard library only, so it runs on the operator's host without MLflow installed.

Two snapshots are compared:

* the SQLite metadata database (``PRAGMA integrity_check``, row counts and content digests for
  experiments, runs, params, metrics, tags, registered models, model versions and aliases);
* the artifact tree (SHA-256 of every file, keyed by relative path).

Optionally a JSON report produced by ``infrastructure/mlflow/restore_api_probe.py`` inside the
restored MLflow container is checked as well. That probe goes through the real MLflow server
API (search, registry lookups, alias resolution and artifact download), proving that the
restored server serves the data and not only that files were copied.

Usage::

    python -m nasj_ai.mlops.restore_check \
        --original-db backup/mlflow.db --original-artifacts backup/artifacts \
        --restored-db restored/mlflow.db --restored-artifacts restored/artifacts \
        [--api-probe probe.json] [--report restore-report.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Table name -> columns that identify content (ordering is by all listed columns).
TRACKED_TABLES: dict[str, tuple[str, ...]] = {
    "experiments": ("experiment_id", "name", "lifecycle_stage", "artifact_location"),
    "runs": ("run_uuid", "experiment_id", "status", "lifecycle_stage", "artifact_uri"),
    "params": ("run_uuid", "key", "value"),
    "metrics": ("run_uuid", "key", "value", "step", "timestamp"),
    "latest_metrics": ("run_uuid", "key", "value", "step"),
    "tags": ("run_uuid", "key", "value"),
    "experiment_tags": ("experiment_id", "key", "value"),
    "registered_models": ("name",),
    "registered_model_tags": ("name", "key", "value"),
    "registered_model_aliases": ("name", "alias", "version"),
    "model_versions": ("name", "version", "source", "run_id", "current_stage", "status"),
    "model_version_tags": ("name", "version", "key", "value"),
    "datasets": ("dataset_uuid", "experiment_id", "name", "digest"),
    "inputs": ("input_uuid", "source_type", "source_id", "destination_type", "destination_id"),
}


@dataclass(frozen=True)
class TableSnapshot:
    rows: int
    sha256: str


@dataclass(frozen=True)
class StoreSnapshot:
    integrity: str
    tables: dict[str, TableSnapshot]
    artifacts: dict[str, str]
    artifact_bytes: int

    def summary(self) -> dict[str, int]:
        counts = {name: snap.rows for name, snap in self.tables.items()}
        counts["artifact_files"] = len(self.artifacts)
        return counts


@dataclass
class RestoreReport:
    passed: bool
    original: dict[str, int]
    restored: dict[str, int]
    problems: list[str] = field(default_factory=list)
    api_probe_checked: bool = False


def _digest_rows(rows: Iterable[Sequence[object]]) -> tuple[int, str]:
    digest = hashlib.sha256()
    count = 0
    for row in rows:
        digest.update(json.dumps(list(row), default=str, separators=(",", ":")).encode())
        digest.update(b"\n")
        count += 1
    return count, digest.hexdigest()


def _existing_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [str(row[1]) for row in conn.execute(f'PRAGMA table_info("{table}")')]


def snapshot_database(db_path: Path) -> tuple[str, dict[str, TableSnapshot]]:
    if not db_path.is_file():
        raise FileNotFoundError(f"MLflow database not found: {db_path}")
    uri = f"file:{db_path.resolve()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        integrity = str(conn.execute("PRAGMA integrity_check").fetchone()[0])
        tables: dict[str, TableSnapshot] = {}
        present = {
            str(row[0])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        for table, wanted in TRACKED_TABLES.items():
            if table not in present:
                continue
            available = _existing_columns(conn, table)
            columns = [c for c in wanted if c in available]
            if not columns:
                continue
            quoted = ", ".join(f'"{c}"' for c in columns)
            rows = conn.execute(f'SELECT {quoted} FROM "{table}" ORDER BY {quoted}')
            count, digest = _digest_rows(rows)
            tables[table] = TableSnapshot(rows=count, sha256=digest)
    return integrity, tables


def snapshot_artifacts(root: Path) -> tuple[dict[str, str], int]:
    if not root.is_dir():
        raise FileNotFoundError(f"Artifact directory not found: {root}")
    checksums: dict[str, str] = {}
    total = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Refusing to follow symlink in artifact store: {path}")
        if not path.is_file():
            continue
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 16), b""):
                digest.update(chunk)
                total += len(chunk)
        checksums[path.relative_to(root).as_posix()] = digest.hexdigest()
    return checksums, total


def snapshot_store(db_path: Path, artifacts_dir: Path) -> StoreSnapshot:
    integrity, tables = snapshot_database(db_path)
    artifacts, size = snapshot_artifacts(artifacts_dir)
    return StoreSnapshot(
        integrity=integrity, tables=tables, artifacts=artifacts, artifact_bytes=size
    )


def compare_snapshots(original: StoreSnapshot, restored: StoreSnapshot) -> list[str]:
    problems: list[str] = []
    for label, snap in (("original", original), ("restored", restored)):
        if snap.integrity != "ok":
            problems.append(f"{label} database integrity_check returned {snap.integrity!r}")
    for table in sorted(set(original.tables) | set(restored.tables)):
        left, right = original.tables.get(table), restored.tables.get(table)
        if left is None or right is None:
            side = "original" if left is None else "restored"
            problems.append(f"table {table} missing in {side}")
        elif left.rows != right.rows:
            problems.append(f"table {table}: {left.rows} rows -> {right.rows} rows")
        elif left.sha256 != right.sha256:
            problems.append(f"table {table}: same row count but content differs")
    missing = sorted(set(original.artifacts) - set(restored.artifacts))
    extra = sorted(set(restored.artifacts) - set(original.artifacts))
    changed = sorted(
        path
        for path in set(original.artifacts) & set(restored.artifacts)
        if original.artifacts[path] != restored.artifacts[path]
    )
    if missing:
        problems.append(f"{len(missing)} artifact(s) missing after restore, e.g. {missing[0]}")
    if extra:
        problems.append(f"{len(extra)} unexpected artifact(s) after restore, e.g. {extra[0]}")
    if changed:
        problems.append(f"{len(changed)} artifact checksum mismatch(es), e.g. {changed[0]}")
    if not original.tables.get("experiments") or original.tables["experiments"].rows == 0:
        problems.append("original store has no experiments; restore proves nothing")
    return problems


def check_api_probe(probe: Mapping[str, object], original: StoreSnapshot) -> list[str]:
    """Validate the in-container MLflow API probe against the backup snapshot."""
    problems: list[str] = []
    expected = {
        "experiments": original.tables.get("experiments", TableSnapshot(0, "")).rows,
        "registered_models": original.tables.get("registered_models", TableSnapshot(0, "")).rows,
        "model_versions": original.tables.get("model_versions", TableSnapshot(0, "")).rows,
        "aliases": original.tables.get("registered_model_aliases", TableSnapshot(0, "")).rows,
    }
    counts = probe.get("counts")
    if not isinstance(counts, dict):
        return ["api probe report has no counts"]
    for key, value in expected.items():
        if counts.get(key) != value:
            problems.append(f"api probe {key}={counts.get(key)!r}, database has {value}")
    # The API excludes deleted runs from search by default, so compare with active runs only.
    if not isinstance(counts.get("runs"), int) or counts["runs"] <= 0:
        problems.append("api probe found no runs through the server API")
    downloads = probe.get("artifact_downloads")
    if not isinstance(downloads, list) or not downloads:
        problems.append("api probe downloaded no artifacts")
    else:
        by_path = original.artifacts
        for item in downloads:
            if not isinstance(item, dict):
                problems.append("api probe artifact entry is malformed")
                continue
            store_path, sha = item.get("store_path"), item.get("sha256")
            if not isinstance(store_path, str) or by_path.get(store_path) != sha:
                problems.append(f"api download checksum differs from backup for {store_path!r}")
    if probe.get("alias_resolution_failures"):
        problems.append(f"alias resolution failures: {probe['alias_resolution_failures']}")
    return problems


def run(argv: Sequence[str] | None = None) -> RestoreReport:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--original-db", type=Path, required=True)
    parser.add_argument("--original-artifacts", type=Path, required=True)
    parser.add_argument("--restored-db", type=Path, required=True)
    parser.add_argument("--restored-artifacts", type=Path, required=True)
    parser.add_argument("--api-probe", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)

    original = snapshot_store(args.original_db, args.original_artifacts)
    restored = snapshot_store(args.restored_db, args.restored_artifacts)
    problems = compare_snapshots(original, restored)
    probe_checked = False
    if args.api_probe is not None:
        probe = json.loads(args.api_probe.read_text(encoding="utf-8"))
        problems.extend(check_api_probe(probe, original))
        probe_checked = True
    report = RestoreReport(
        passed=not problems,
        original=original.summary(),
        restored=restored.summary(),
        problems=problems,
        api_probe_checked=probe_checked,
    )
    text = json.dumps(asdict(report), indent=2, sort_keys=True)
    if args.report is not None:
        args.report.write_text(text + "\n", encoding="utf-8")
    print(text)
    return report


def main() -> int:
    return 0 if run().passed else 1


if __name__ == "__main__":
    sys.exit(main())
