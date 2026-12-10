#!/usr/bin/env python3
"""Check retained drain diagnostics without exposing application data."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("blue-green-prototype.py")
SPEC = importlib.util.spec_from_file_location("bluegreen", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class DrainDiagnosticsTests(unittest.TestCase):
    def test_reused_pid_does_not_block_old_generation_drain(self):
        controller = object.__new__(MODULE.Controller)
        controller.c = {"drain_timeout": 1}
        controller.read_state = lambda **_kwargs: {"old_nginx_workers": ["123"], "old_nginx_worker_start_ticks": {"123": 10}}
        controller.process_start_ticks = lambda _pid: 11
        controller.drain_diagnostics = lambda *_a, **_k: None
        calls = []
        controller.unit = lambda name, action, **_kwargs: calls.append((name, action))
        controller.drain("blue")
        self.assertEqual(calls, [("nasj-api@blue.service", "stop"), ("nasj-web@blue.service", "stop")])

    def test_rollback_keeps_original_generation_and_drains_candidate(self):
        controller = object.__new__(MODULE.Controller)
        controller.active_nginx_workers = lambda: ["100", "101", "102"]
        controller.process_start_ticks = lambda pid: {"100": 7, "101": 8, "102": 12}[pid]
        workers, draining, identities = controller.rollback_worker_generations({"old_nginx_worker_start_ticks": {"100": 7, "102": 9}})
        self.assertEqual(workers, ["100", "101", "102"])
        self.assertEqual(draining, ["101", "102"])
        self.assertEqual(identities, {"101": 8, "102": 12})

    def test_rollback_ignores_reused_pid_and_records_failure(self):
        controller = object.__new__(MODULE.Controller)
        controller.c = {"drain_timeout": 0.01}
        phases = []
        controller.drain_diagnostics = lambda phase, *_a: phases.append(phase)
        controller.process_start_ticks = lambda _pid: 11
        controller.drain_pids(["123"], {"123": 10})
        self.assertEqual(phases, ["rollback_draining"])
        phases.clear()
        with self.assertRaises(MODULE.DeployError):
            controller.drain_pids(["123"], {"123": 11})
        self.assertEqual(phases[-1], "rollback_drain_failed")

    def test_records_worker_identity_and_filters_nonqualification_sockets(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = object.__new__(MODULE.Controller)
            controller.state_dir = Path(directory)
            controller.run = lambda *_a, **_k: subprocess.CompletedProcess([], 0, "ESTAB 0 0 127.0.0.1:8088 127.0.0.1:40000 users:((\"nginx\",pid=123,fd=4))\nESTAB 0 0 10.0.0.1:123 10.0.0.2:456\n", "")
            controller.drain_diagnostics("before_reload", [str(os.getpid())])
            path = Path(directory) / "qualification-drain-diagnostics.jsonl"
            row = json.loads(path.read_text())
            self.assertEqual(row["phase"], "before_reload")
            self.assertEqual(row["workers"][0]["pid"], os.getpid())
            self.assertGreater(row["workers"][0]["start_ticks"], 0)
            self.assertEqual(len(row["sockets"]), 1)
            self.assertNotIn("10.0.0.2", path.read_text())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_gone_worker_is_recorded(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = object.__new__(MODULE.Controller)
            controller.state_dir = Path(directory)
            controller.run = lambda *_a, **_k: subprocess.CompletedProcess([], 0, "", "")
            controller.drain_diagnostics("drain_failed", ["999999999"])
            row = json.loads((Path(directory) / "qualification-drain-diagnostics.jsonl").read_text())
            self.assertTrue(row["workers"][0]["gone"])


if __name__ == "__main__":
    unittest.main()
