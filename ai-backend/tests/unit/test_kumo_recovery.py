import argparse
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from nasj_ai.mlops import kumo_recovery as recovery
from nasj_ai.mlops import recovery_snapshot as capture
from nasj_ai.mlops.kumo_qualification import FILENAME as DECISION_FILE
from nasj_ai.mlops.kumo_qualification import POLICY_ID
from nasj_ai.research.archive import Rejected, create_private
from nasj_ai.research.kumo_catalog import CANDIDATE, VERSION
from nasj_ai.research.kumo_catalog_cli import FILENAME as CATALOG_FILE
from nasj_ai.research.kumo_history import digest
from nasj_ai.research.kumo_package import ARCHIVE, CHECKPOINT, FROZEN, THRESHOLDS
from nasj_ai.research.kumo_store import encode


def fixture_db(root: Path) -> tuple[Path, Path]:
    root.mkdir(mode=0o700)
    database = root / "mlflow.db"
    artifacts = root / "artifacts"
    run_id = "1" * 32
    model = artifacts / "5" / run_id / "artifacts" / "research.json"
    model.parent.mkdir(parents=True)
    model.write_bytes(b'{"fixture":true}')
    with sqlite3.connect(database) as conn:
        conn.executescript(f"""
        CREATE TABLE alembic_version(version_num TEXT);
        INSERT INTO alembic_version VALUES ('f4a9b2c7d1e6');
        CREATE TABLE experiments(experiment_id INTEGER, name TEXT, artifact_location TEXT);
        INSERT INTO experiments VALUES (5, 'fixture', 'mlflow-artifacts:/5');
        CREATE TABLE runs(run_uuid TEXT, experiment_id INTEGER, artifact_uri TEXT, status TEXT,
                          lifecycle_stage TEXT, start_time INT, end_time INT);
        INSERT INTO runs VALUES ('{run_id}', 5, 'mlflow-artifacts:/5/{run_id}/artifacts',
                                'FINISHED', 'active', 101, 202);
        CREATE TABLE model_versions(name TEXT, version INTEGER, source TEXT, storage_location TEXT,
                                    run_id TEXT);
        INSERT INTO model_versions VALUES ('fixture', 1, 'runs:/{run_id}/research.json',
                                           'runs:/{run_id}/research.json', '{run_id}');
        CREATE TABLE registered_models(name TEXT);
        INSERT INTO registered_models VALUES ('fixture');
        CREATE TABLE registered_model_aliases(name TEXT, alias TEXT, version INTEGER);
        INSERT INTO registered_model_aliases VALUES ('fixture', 'local-only', 1);
        CREATE TABLE logged_models(artifact_location TEXT);
        CREATE TABLE metrics(run_uuid TEXT, key TEXT, value FLOAT, step INT, timestamp INT);
        INSERT INTO metrics VALUES ('{run_id}', 'example', 0.25, 0, 101);
        INSERT INTO metrics VALUES ('{run_id}', 'example', 0.5, 1, 202);
        CREATE TABLE secrets(name TEXT);
        CREATE TABLE webhooks(name TEXT);
        CREATE TABLE endpoints(name TEXT);
        """)
    return database, artifacts


def test_online_backup_preserves_wal_commits_and_metric_history(tmp_path: Path) -> None:
    db, artifacts = fixture_db(tmp_path / "source")
    with sqlite3.connect(db) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("INSERT INTO metrics VALUES (?, 'example', 0.7, 2, 303)", ("1" * 32,))
        writer.commit()
        assert db.with_name("mlflow.db-wal").stat().st_size > 0
        stage = tmp_path / "snapshot"
        result = capture.snapshot(db, artifacts, stage)
        assert result["journal_mode"] == "wal"
        assert result["database"]["tables"]["metrics"]["rows"] == 3
        with capture.read_db(stage / "mlflow.db") as restored:
            assert restored.execute("SELECT value FROM metrics ORDER BY step").fetchall() == [
                (0.25,),
                (0.5,),
                (0.7,),
            ]
        assert capture.tree(stage / "artifacts")[:2] == capture.tree(artifacts)[:2]
        assert not (stage / "mlflow.db-wal").exists()


@pytest.mark.parametrize("mutation", ["commit", "artifact", "missing", "database", "active"])
def test_capture_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    db, artifacts = fixture_db(tmp_path / "source")
    real_copy = capture.copy_tree
    artifact = next(x for x in artifacts.rglob("*.json"))
    if mutation == "missing":
        artifact.unlink()
    if mutation == "database":
        db.write_bytes(b"not SQLite")
    if mutation == "active":
        with sqlite3.connect(db) as writer:
            writer.execute("UPDATE runs SET status='RUNNING'")

    def interfering_copy(*args: Any) -> None:
        real_copy(*args)
        if mutation == "commit":
            with sqlite3.connect(db) as writer:
                writer.execute("UPDATE metrics SET value=0.01")
        if mutation == "artifact":
            original = artifact.read_bytes()
            artifact.write_bytes(b"changed while snapshot in progress")
            artifact.write_bytes(original)

    monkeypatch.setattr(capture, "copy_tree", interfering_copy)
    with pytest.raises((ValueError, sqlite3.DatabaseError)):
        capture.snapshot(db, artifacts, tmp_path / "snapshot")


def private_file(path: Path, content: bytes) -> None:
    missing = []
    parent = path.parent
    while not parent.exists():
        missing.append(parent)
        parent = parent.parent
    for item in reversed(missing):
        item.mkdir(mode=0o700)
    with create_private(path) as handle:
        handle.write(content)


@pytest.fixture
def bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, recovery.BackupManifest]:
    stage = tmp_path / "backup"
    stage.mkdir(mode=0o700)
    db, artifacts = fixture_db(tmp_path / "source")
    captured = capture.snapshot(db, artifacts, stage / "mlflow")
    snapshot = recovery.Snapshot.model_validate_json(
        encode(captured | {"mlflow_version": "3.18.0"})
    )
    sha = digest
    fixture = recovery.RESEARCH.model_copy(
        update={
            "archive_sha256": sha(b"archive"),
            "checkpoint_sha256": sha(b"opaque"),
            "thresholds_sha256": sha(b"thresholds"),
            "receipt_sha256": sha(b"receipt"),
            "descriptor_sha256": sha(b"descriptor"),
            "decision_sha256": sha(b"decision"),
        }
    )
    monkeypatch.setattr(recovery, "RESEARCH", fixture)
    monkeypatch.setattr(
        recovery,
        "FROZEN",
        replace(
            FROZEN,
            hashes={
                **FROZEN.hashes,
                ARCHIVE: fixture.archive_sha256,
            },
        ),
    )
    root = stage / "research"
    package = root / "packages" / "sha256" / fixture.archive_sha256
    files = {
        package / "original" / ARCHIVE: b"archive",
        package / "artifacts" / CHECKPOINT: b"opaque",
        package / "artifacts" / THRESHOLDS: b"thresholds",
        package / "receipt.json": b"receipt",
        root / "catalog" / CANDIDATE / VERSION / CATALOG_FILE: b"descriptor",
        root / "qualification" / CANDIDATE / POLICY_ID / DECISION_FILE: b"decision",
    }
    for name, content in files.items():
        private_file(name, content)
    source = recovery.Source(
        tracking_uri="http://127.0.0.1:5000",
        container_id="1" * 64,
        image_id="sha256:" + "2" * 64,
        infrastructure_sha256="3" * 64,
        dependency_lock_sha256="4" * 64,
        git_head="5" * 40,
    )
    manifest = recovery.manifest_for(stage, source, snapshot)
    raw = encode(manifest.model_dump(mode="json"))
    private_file(stage / recovery.MANIFEST, raw)
    private_file(stage / recovery.MARKER, (sha(raw) + "\n").encode())
    return stage, manifest


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "modified",
        "unexpected",
        "manifest",
        "incomplete",
        "symlink",
        "duplicate",
        "traversal",
    ],
)
def test_backup_rejects_corruption(
    bundle: tuple[Path, recovery.BackupManifest], mutation: str
) -> None:
    stage, manifest = bundle
    target = next(stage.glob("mlflow/artifacts/**/*.json"))
    if mutation == "missing":
        target.unlink()
    if mutation == "modified":
        target.write_bytes(b"modified")
    if mutation == "unexpected":
        private_file(stage / "unexpected", b"extra")
    if mutation == "incomplete":
        (stage / recovery.MARKER).unlink()
    if mutation == "symlink":
        target.unlink()
        target.symlink_to("/dev/null")
    if mutation in {"manifest", "duplicate", "traversal"}:
        raw = encode(manifest.model_dump(mode="json"))
        if mutation == "manifest":
            raw = raw.replace(b"nasj.private-research-backup/1", b"nasj.private-research-backup/9")
        if mutation == "duplicate":
            raw = raw.replace(b'"total_files":', b'"total_files": 1, "total_files":')
        if mutation == "traversal":
            raw = raw.replace(b'"mlflow/mlflow.db": {', b'"mlflow/../mlflow.db": {')
        (stage / recovery.MANIFEST).write_bytes(raw)
        (stage / recovery.MARKER).write_text(digest(raw) + "\n")
    with pytest.raises((Rejected, ValueError, OSError)):
        recovery.verify_backup(stage)


def test_trusted_manifest_pin_and_capacity(bundle: tuple[Path, recovery.BackupManifest]) -> None:
    stage, manifest = bundle
    assert recovery.verify_backup(stage)[0] == manifest
    with pytest.raises(Rejected, match="Trusted"):
        recovery.verify_backup(stage, "0" * 64)
    with pytest.raises(Rejected, match="Insufficient"):
        recovery.capacity([(stage, 1 << 60)])


def test_concurrent_publishers_and_interrupted_stage(tmp_path: Path) -> None:
    stage = tmp_path / ".sample.stage"
    stage.mkdir(mode=0o700)
    private_file(stage / ".recovery-owner", b"sample")
    private_file(stage / "payload" / "partial", b"unpublished")

    def worker(index: int) -> int:
        with recovery.staging(tmp_path, "sample") as payload:
            assert not (payload / "partial").exists()
            private_file(payload / "ready", str(index).encode())
            payload.rename(tmp_path / f"completed-{index}")
        return index

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(worker, [1, 2])) == [1, 2]
    assert not stage.exists()
    with pytest.raises(RuntimeError), recovery.staging(tmp_path, "sample") as payload:
        private_file(payload / "failed", b"incomplete")
        raise RuntimeError("interrupted")
    assert not stage.exists()
    assert capture.file_sha(tmp_path / "completed-1" / "ready")[0] == 1


def test_copy_restore_keeps_source_and_rejects_existing_destination(
    bundle: tuple[Path, recovery.BackupManifest], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup, manifest = bundle
    before = capture.tree(backup)
    restored = tmp_path / "restored"
    args = argparse.Namespace(
        backup_dir=backup,
        restore_dir=restored,
        restored_uri="http://127.0.0.1:5547",
        package=tmp_path / "original" / "packages" / "sha256" / "digest",
        catalog=tmp_path / "original" / "catalog",
        decisions=tmp_path / "original" / "qualification",
        expected_manifest_sha256=None,
    )

    def inspect(
        backup_path: Path,
        restored_path: Path,
        uri: str,
        candidate: recovery.BackupManifest,
    ) -> dict[str, str]:
        assert backup_path == backup and restored_path == restored and uri == args.restored_uri
        assert manifest == candidate
        recovery.verify_store(restored_path, manifest)
        assert (restored_path / "mlflow" / "mlflow.db").stat().st_ino != (
            backup_path / "mlflow" / "mlflow.db"
        ).stat().st_ino
        return {"status": "FIXTURE_VERIFIED"}

    monkeypatch.setattr(recovery, "verify_restored", inspect)
    result = recovery.restore(args, existing=False)
    assert result["status"] == "FIXTURE_VERIFIED"
    assert capture.tree(backup) == before
    with pytest.raises(Rejected, match="already exists"):
        recovery.restore(args, existing=False)

    broken = tmp_path / "broken"
    shutil.copytree(backup, broken)
    (broken / recovery.MARKER).unlink()
    args.backup_dir = broken
    args.restore_dir = tmp_path / "new"
    with pytest.raises(OSError):
        recovery.restore(args, existing=False)
    assert not args.restore_dir.exists()


@pytest.mark.parametrize(
    "uri", ["http://0.0.0.0:5000", "http://127.0.0.1:1234/../", "file:///tmp/db"]
)
def test_rejects_unsafe_restored_tracking_uri(uri: str) -> None:
    with pytest.raises(Rejected):
        recovery.port(uri)
