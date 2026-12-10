import importlib.util
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import subprocess


MODULE_PATH = Path(__file__).with_name("measure-blue-green.py")
SPEC = importlib.util.spec_from_file_location("measure_blue_green", MODULE_PATH)
assert SPEC and SPEC.loader
measure = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(measure)


class ResourcePreflightTests(unittest.TestCase):
    def test_storage_and_broker_checks_fail_closed(self):
        healthy = SimpleNamespace(f_bavail=6 * 1024**3, f_frsize=1, f_favail=20000)
        alarm = subprocess.CompletedProcess([], 0, "Free disk space alarm", "")
        no_alarm = subprocess.CompletedProcess([], 0, "Node reported no alarms", "")
        with patch.object(measure.os, "statvfs", return_value=healthy), patch.object(measure.subprocess, "run", return_value=no_alarm):
            self.assertEqual(measure.qualification_resource_preflight({"release_root": "/tmp"})["broker_alarms"], "none")
        with patch.object(measure.os, "statvfs", return_value=healthy), patch.object(measure.subprocess, "run", return_value=alarm), self.assertRaises(ValueError):
            measure.qualification_resource_preflight({"release_root": "/tmp"})
        for unhealthy in (SimpleNamespace(f_bavail=1, f_frsize=1, f_favail=20000), SimpleNamespace(f_bavail=6 * 1024**3, f_frsize=1, f_favail=5)):
            with patch.object(measure.os, "statvfs", return_value=unhealthy), self.assertRaises(ValueError):
                measure.qualification_resource_preflight({"release_root": "/tmp"})


class QualificationLockTests(unittest.TestCase):
    def test_inherited_lock_preserves_exclusive_ownership(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "qualification.lock"
            first = measure.acquire_qualification_lock(path, "owner")
            inherited = os.dup(first)
            try:
                self.assertEqual(measure.adopt_qualification_lock(path, "trial", inherited), inherited)
                self.assertEqual(json.loads(path.read_text())["run_id"], "trial")
                with self.assertRaises(BlockingIOError):
                    measure.acquire_qualification_lock(path, "contender")
                other = Path(directory) / "other.lock"
                other.touch()
                with self.assertRaises(ValueError):
                    measure.adopt_qualification_lock(other, "trial", inherited)
            finally:
                os.close(inherited)
                os.close(first)

    def test_lock_refuses_a_second_run_until_the_first_releases_it(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "qualification.lock"
            first = measure.acquire_qualification_lock(path, "trial-001")
            try:
                owner = json.loads(path.read_text())
                self.assertEqual(owner["run_id"], "trial-001")
                with self.assertRaises(BlockingIOError):
                    measure.acquire_qualification_lock(path, "trial-002")
            finally:
                os.close(first)

            second = measure.acquire_qualification_lock(path, "trial-002")
            try:
                self.assertEqual(json.loads(path.read_text())["run_id"], "trial-002")
            finally:
                os.close(second)

    def test_lock_rejects_unsafe_run_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                measure.acquire_qualification_lock(Path(directory) / "qualification.lock", "../trial")

    def test_run_manifest_pins_every_trial_input_and_detects_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            contents = {
                "controller_script_path": b"deployment controller",
                "candidate_release_path": b"candidate release",
                "workload_script_path": b"workload script",
                "http_request_helper_path": b"isolated HTTP request helper",
                "assistant_worker_path": b"assistant worker",
                "assistant_provider_path": b"assistant provider",
                "accounts_path": b"synthetic accounts fixture",
                "database_fixture_path": b"fixed database fixture",
                "fixture_restore_script_path": b"restore fixture",
                "scheduling_configuration_path": b"scheduling profile",
                "resource_policy_script_path": b"resource policy script",
                "backup_hook_path": b"backup hook",
                "backup_config_path": b"backup config",
                "neon_configuration_path": b"synthetic Neon config",
                "neon_refresh_script_path": b"Neon refresh helper",
                "backup_verify_script_path": b"backup restore verifier",
                "backup_evidence_script_path": b"backup evidence SQL",
                "backup_retention_script_path": b"backup retention helper",
                "trial_operation_path": b"trial operation",
                "host_operation_path": b"host-side operation coordinator",
                "measurement_script_path": b"measurement controller",
            }
            manifest = {
                "run_id": "trial-003",
                "controller_revision": "b" * 40 + "+sha256:" + "a" * 64,
                "candidate_release": "c" * 40,
            }
            for path_key, content in contents.items():
                file_path = root / path_key
                file_path.write_bytes(content)
                digest_key = measure.PINNED_FILES[path_key]
                manifest[path_key] = str(file_path)
                manifest[digest_key] = hashlib.sha256(content).hexdigest()
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps(manifest))

            pinned, raw, observed = measure.load_run_manifest(manifest_path, "trial-003")
            self.assertEqual(pinned["candidate_release"], "c" * 40)
            self.assertEqual(len(observed), len(contents))
            self.assertEqual(measure.changed_pins(manifest_path, raw, pinned), [])

            Path(manifest["workload_script_path"]).write_bytes(b"changed workload")
            self.assertEqual(measure.changed_pins(manifest_path, raw, pinned), ["workload_script_path"])

    def test_manifest_must_match_run_id(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            contents = {
                "controller_script_path": b"deployment controller",
                "candidate_release_path": b"candidate release",
                "workload_script_path": b"workload script",
                "http_request_helper_path": b"isolated HTTP request helper",
                "assistant_worker_path": b"assistant worker",
                "assistant_provider_path": b"assistant provider",
                "accounts_path": b"synthetic accounts fixture",
                "database_fixture_path": b"fixed database fixture",
                "fixture_restore_script_path": b"restore fixture",
                "scheduling_configuration_path": b"scheduling profile",
                "resource_policy_script_path": b"resource policy script",
                "backup_hook_path": b"backup hook",
                "backup_config_path": b"backup config",
                "neon_configuration_path": b"synthetic Neon config",
                "neon_refresh_script_path": b"Neon refresh helper",
                "backup_verify_script_path": b"backup restore verifier",
                "backup_evidence_script_path": b"backup evidence SQL",
                "backup_retention_script_path": b"backup retention helper",
                "trial_operation_path": b"trial operation",
                "host_operation_path": b"host-side operation coordinator",
                "measurement_script_path": b"measurement controller",
            }
            manifest = {"run_id": "trial-004", "controller_revision": "b" * 40, "candidate_release": "c" * 40}
            for path_key, content in contents.items():
                file_path = root / path_key
                file_path.write_bytes(content)
                manifest[path_key] = str(file_path)
                manifest[measure.PINNED_FILES[path_key]] = hashlib.sha256(content).hexdigest()
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "does not match"):
                measure.load_run_manifest(manifest_path, "trial-other")


if __name__ == "__main__":
    unittest.main()
