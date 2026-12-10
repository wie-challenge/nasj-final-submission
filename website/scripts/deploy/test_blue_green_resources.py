#!/usr/bin/env python3
"""Exercise fail-closed storage, inode and broker-alarm qualification checks."""
import importlib.util
from pathlib import Path
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("bluegreen", Path(__file__).with_name("blue-green-prototype.py"))
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.controller = object.__new__(MODULE.Controller)
        self.controller.c = {"qualification_mode": True}
        self.controller.root = Path("/")
        self.controller.run = lambda *_a, **_k: subprocess.CompletedProcess([], 0, "Node reported no alarms, local or clusterwide", "")

    def check(self, free, inodes):
        with patch.object(MODULE.os, "statvfs", return_value=SimpleNamespace(f_bavail=free, f_frsize=1, f_favail=inodes)):
            self.controller.check_qualification_resources()

    def test_healthy_resources_pass(self):
        self.check(6 * 1024**3, 20000)

    def test_low_bytes_and_inodes_fail(self):
        for free, inodes in ((1024, 20000), (6 * 1024**3, 9999)):
            with self.subTest(free=free, inodes=inodes), self.assertRaisesRegex(MODULE.DeployError, "storage insufficient"):
                self.check(free, inodes)

    def test_broker_alarm_or_unknown_status_fails(self):
        for status, output in ((0, "Free disk space alarm"), (0, "Memory alarm"), (1, "")):
            self.controller.run = lambda *_a, **_k: subprocess.CompletedProcess([], status, output, "")
            with self.subTest(status=status, output=output), self.assertRaisesRegex(MODULE.DeployError, "broker alarm"):
                self.check(6 * 1024**3, 20000)


if __name__ == "__main__":
    unittest.main()
