"""Tests for the MLflow backup/restore comparison (synthetic SQLite store, no MLflow needed)."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from nasj_ai.mlops.restore_check import (
    check_api_probe,
    compare_snapshots,
    run,
    snapshot_store,
)

SCHEMA = """
CREATE TABLE experiments (experiment_id INTEGER PRIMARY KEY, name TEXT, lifecycle_stage TEXT,
    artifact_location TEXT);
CREATE TABLE runs (run_uuid TEXT PRIMARY KEY, experiment_id INTEGER, status TEXT,
    lifecycle_stage TEXT, artifact_uri TEXT);
CREATE TABLE params (run_uuid TEXT, key TEXT, value TEXT);
CREATE TABLE metrics (run_uuid TEXT, key TEXT, value REAL, step INTEGER, timestamp INTEGER);
CREATE TABLE registered_models (name TEXT PRIMARY KEY);
CREATE TABLE registered_model_aliases (name TEXT, alias TEXT, version INTEGER);
CREATE TABLE model_versions (name TEXT, version INTEGER, source TEXT, run_id TEXT,
    current_stage TEXT, status TEXT);
"""


def _make_store(root: Path) -> tuple[Path, Path]:
    db = root / "mlflow.db"
    artifacts = root / "artifacts"
    root.mkdir(parents=True)
    with sqlite3.connect(db) as conn:
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT INTO experiments VALUES (1, 'nasj/mlops/smoke-tests', 'active', "
            "'mlflow-artifacts:/1')"
        )
        conn.execute(
            "INSERT INTO runs VALUES ('r1', 1, 'FINISHED', 'active', "
            "'mlflow-artifacts:/1/r1/artifacts')"
        )
        conn.execute("INSERT INTO params VALUES ('r1', 'seed', '42')")
        conn.execute("INSERT INTO metrics VALUES ('r1', 'test/macro_f1', 0.7, 0, 1)")
        conn.execute("INSERT INTO registered_models VALUES ('nasj-mlops-smoke-test-model')")
        conn.execute(
            "INSERT INTO model_versions VALUES ('nasj-mlops-smoke-test-model', 1, "
            "'runs:/r1/fixture', 'r1', 'None', 'READY')"
        )
        conn.execute(
            "INSERT INTO registered_model_aliases VALUES ('nasj-mlops-smoke-test-model', "
            "'smoke-test', 1)"
        )
    (artifacts / "1" / "r1" / "artifacts").mkdir(parents=True)
    (artifacts / "1" / "r1" / "artifacts" / "report.json").write_text('{"ok":true}')
    return db, artifacts


def _clone(src_root: Path, dst_root: Path) -> tuple[Path, Path]:
    shutil.copytree(src_root, dst_root)
    return dst_root / "mlflow.db", dst_root / "artifacts"


def test_identical_restore_passes(tmp_path: Path) -> None:
    db, art = _make_store(tmp_path / "backup")
    rdb, rart = _clone(tmp_path / "backup", tmp_path / "restored")
    assert compare_snapshots(snapshot_store(db, art), snapshot_store(rdb, rart)) == []


def test_lost_metric_row_is_detected(tmp_path: Path) -> None:
    db, art = _make_store(tmp_path / "backup")
    rdb, rart = _clone(tmp_path / "backup", tmp_path / "restored")
    with sqlite3.connect(rdb) as conn:
        conn.execute("DELETE FROM metrics")
    problems = compare_snapshots(snapshot_store(db, art), snapshot_store(rdb, rart))
    assert any("table metrics: 1 rows -> 0 rows" in p for p in problems)


def test_changed_value_with_same_count_is_detected(tmp_path: Path) -> None:
    db, art = _make_store(tmp_path / "backup")
    rdb, rart = _clone(tmp_path / "backup", tmp_path / "restored")
    with sqlite3.connect(rdb) as conn:
        conn.execute("UPDATE registered_model_aliases SET version = 2")
    problems = compare_snapshots(snapshot_store(db, art), snapshot_store(rdb, rart))
    expected = "registered_model_aliases: same row count but content differs"
    assert any(expected in p for p in problems)


def test_artifact_corruption_and_loss_are_detected(tmp_path: Path) -> None:
    db, art = _make_store(tmp_path / "backup")
    rdb, rart = _clone(tmp_path / "backup", tmp_path / "restored")
    (rart / "1" / "r1" / "artifacts" / "report.json").write_text('{"ok":false}')
    problems = compare_snapshots(snapshot_store(db, art), snapshot_store(rdb, rart))
    assert any("checksum mismatch" in p for p in problems)
    (rart / "1" / "r1" / "artifacts" / "report.json").unlink()
    problems = compare_snapshots(snapshot_store(db, art), snapshot_store(rdb, rart))
    assert any("missing after restore" in p for p in problems)


def test_empty_store_is_not_a_meaningful_pass(tmp_path: Path) -> None:
    db, art = _make_store(tmp_path / "backup")
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM experiments")
    snap = snapshot_store(db, art)
    assert any("restore proves nothing" in p for p in compare_snapshots(snap, snap))


def test_api_probe_is_checked_against_backup(tmp_path: Path) -> None:
    db, art = _make_store(tmp_path / "backup")
    snap = snapshot_store(db, art)
    sha = hashlib.sha256(b'{"ok":true}').hexdigest()
    good = {
        "counts": {
            "experiments": 1,
            "runs": 1,
            "registered_models": 1,
            "model_versions": 1,
            "aliases": 1,
        },
        "alias_resolution_failures": [],
        "artifact_downloads": [{"store_path": "1/r1/artifacts/report.json", "sha256": sha}],
    }
    assert check_api_probe(good, snap) == []
    bad = json.loads(json.dumps(good))
    bad["counts"]["model_versions"] = 0
    bad["artifact_downloads"][0]["sha256"] = "0" * 64
    bad["alias_resolution_failures"] = ["nasj-mlops-smoke-test-model@smoke-test"]
    problems = check_api_probe(bad, snap)
    assert len(problems) == 3


def test_cli_writes_report_and_fails_on_difference(tmp_path: Path) -> None:
    db, art = _make_store(tmp_path / "backup")
    rdb, rart = _clone(tmp_path / "backup", tmp_path / "restored")
    report_path = tmp_path / "report.json"
    args = [
        "--original-db", str(db), "--original-artifacts", str(art),
        "--restored-db", str(rdb), "--restored-artifacts", str(rart),
        "--report", str(report_path),
    ]  # fmt: skip
    assert run(args).passed
    assert json.loads(report_path.read_text())["passed"] is True
    with sqlite3.connect(rdb) as conn:
        conn.execute("DELETE FROM params")
    assert not run(args).passed


def test_symlinks_in_artifact_store_are_refused(tmp_path: Path) -> None:
    db, art = _make_store(tmp_path / "backup")
    (art / "link").symlink_to(tmp_path)
    with pytest.raises(ValueError):
        snapshot_store(db, art)
