#!/usr/bin/env python3
"""Regression tests: rollback must never route to an unready previous slot."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest
import subprocess
from unittest.mock import Mock


MODULE_PATH = Path(__file__).with_name("blue-green-prototype.py")
SPEC = importlib.util.spec_from_file_location("blue_green_prototype", MODULE_PATH)
assert SPEC and SPEC.loader
bluegreen = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bluegreen)


class RollbackReadinessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.controller = bluegreen.Controller.__new__(bluegreen.Controller)
        self.controller.c = {
            "release_root": str(self.root / "releases"),
            "current_link": str(self.root / "current"),
            "route_dir": str(self.root / "routes"),
            "nginx_active_link": str(self.root / "routes.active.conf"),
            "nginx_config": str(self.root / "nginx.conf"),
        }
        self.controller.run = Mock()
        self.controller.unit = Mock()
        self.controller.write_slot_env = Mock()
        self.controller.wait_ready = Mock()
        self.controller.switch_route = Mock()
        self.controller.drain_pids = Mock()
        self.controller.save_state = Mock()
        self.controller.save_d5_state = Mock()
        self.controller.pending_path = self.root / "pending.json"
        self.controller.pending_path.write_text("pending")
        self.pending = {
            "old_slot": "blue",
            "new_slot": "green",
            "old_release": str(self.root / "releases" / ("a" * 40)),
            "candidate_release": str(self.root / "releases" / ("b" * 40)),
            "releases": {"blue": "a" * 40, "green": "b" * 40},
            "route_changed": True,
            "worker_changed": False,
        }

    def test_api_unready_keeps_candidate_route(self) -> None:
        self.controller.wait_ready.side_effect = bluegreen.DeployError("API readiness deadline")

        with self.assertRaisesRegex(bluegreen.DeployError, "API readiness deadline"):
            self.controller.rollback(self.pending)

        self.controller.wait_ready.assert_called_once_with(3101, 3100)
        self.controller.switch_route.assert_not_called()
        self.controller.drain_pids.assert_not_called()
        self.assertTrue(self.controller.pending_path.exists())

    def test_web_unready_keeps_candidate_route(self) -> None:
        self.controller.wait_ready.side_effect = bluegreen.DeployError("web readiness deadline")

        with self.assertRaisesRegex(bluegreen.DeployError, "web readiness deadline"):
            self.controller.rollback(self.pending)

        self.controller.wait_ready.assert_called_once_with(3101, 3100)
        self.controller.switch_route.assert_not_called()
        self.controller.drain_pids.assert_not_called()
        self.assertTrue(self.controller.pending_path.exists())

    def test_migration_without_explicit_approval_is_rejected_before_backup(self) -> None:
        sha = "c" * 40
        self.controller.c.update({
            "runtime_user": "nasj",
            "node_bin": "/usr/bin/node",
            "runtime_env": "/etc/nasj/runtime.env",
            "approval_dir": str(self.root / "approvals"),
            "backup_hook": str(self.root / "backup-hook"),
            "migration_user": "nasj-migrate",
            "migration_env": "/etc/nasj/migration.env",
        })
        self.controller.run = Mock(return_value=subprocess.CompletedProcess([], 10, "", ""))

        with self.assertRaisesRegex(bluegreen.DeployError, "expand-contract migration approval missing"):
            self.controller.check_schema_and_migrations(self.root, sha, "a" * 40, "b" * 64)

        self.controller.run.assert_called_once()

    def test_stale_or_mismatched_migration_approval_is_rejected(self) -> None:
        sha = "d" * 40
        self.controller.c.update({
            "runtime_user": "nasj",
            "node_bin": "/usr/bin/node",
            "runtime_env": "/etc/nasj/runtime.env",
            "approval_dir": str(self.root / "approvals"),
            "backup_hook": str(self.root / "backup-hook"),
            "migration_user": "nasj-migrate",
            "migration_env": "/etc/nasj/migration.env",
        })
        approval = Path(self.controller.c["approval_dir"]) / sha
        approval.parent.mkdir()
        approval.write_text(f"expand-contract {'a' * 40} sha256:{'f' * 64}\n")
        self.controller.run = Mock(return_value=subprocess.CompletedProcess([], 10, "", ""))

        with self.assertRaisesRegex(bluegreen.DeployError, "expand-contract migration approval missing"):
            self.controller.check_schema_and_migrations(self.root, sha, "a" * 40, "b" * 64)

        self.controller.run.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
