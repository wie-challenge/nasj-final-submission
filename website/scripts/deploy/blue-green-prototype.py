#!/usr/bin/env python3
"""Disposable Nginx/systemd blue-green controller; not the production D5 entrypoint."""

from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import socket
from urllib.error import URLError
from urllib.request import urlopen


SHA_RE = re.compile(r"^[0-9a-f]{40}$")
DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
SLOTS = {"blue": {"api": 3101, "web": 3100}, "green": {"api": 3103, "web": 3102}}


class DeployError(RuntimeError):
    pass


def load_config(path: Path) -> dict:
    st = path.lstat()
    if os.geteuid() != 0 or path.is_symlink() or st.st_uid != 0 or st.st_mode & 0o077:
        raise DeployError("controller config must be root-owned and mode 0600")
    config = json.loads(path.read_text())
    for key in ("release_root", "current_link", "state_dir", "receipt_dir", "nginx_active_link", "nginx_config", "runtime_env", "lock_file", "d5_state_dir", "d5_pending_marker", "attested_enabled_marker"):
        if not isinstance(config.get(key), str) or not config[key].startswith("/"):
            raise DeployError(f"invalid config field: {key}")
    if not isinstance(config.get("public_base_url"), str) or not re.fullmatch(r"https?://[^/]+", config["public_base_url"]):
        raise DeployError("invalid config field: public_base_url")
    if "nginx_bin" in config and (not isinstance(config["nginx_bin"], str) or not config["nginx_bin"].startswith("/")):
        raise DeployError("invalid config field: nginx_bin")
    return config


def atomic_write(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
        dir_fd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


class Controller:
    def __init__(self, config: dict):
        self.c = config
        self.root = Path(config["release_root"]).resolve()
        self.state_dir = Path(config["state_dir"])
        self.state_path = self.state_dir / "state.json"
        self.pending_path = self.state_dir / "pending.json"
        self.lock_path = Path(config["lock_file"])
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.lock = self.lock_path.open("a+")
        fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def run(self, argv: list[str], check: bool = True, **kwargs) -> subprocess.CompletedProcess:
        result = subprocess.run(argv, text=True, capture_output=True, check=False, **kwargs)
        if check and result.returncode:
            message = (result.stderr or result.stdout).strip().splitlines()
            detail = " | ".join(message[-4:]) if message else str(result.returncode)
            raise DeployError(f"command failed ({argv[0]}): {detail}")
        return result

    def save_state(self, state: dict, pending: bool = False) -> None:
        path = self.pending_path if pending else self.state_path
        atomic_write(path, (json.dumps(state, sort_keys=True) + "\n").encode())

    def save_d5_state(self, previous: str, sha: str, digest: str) -> None:
        d5_state = Path(self.c["d5_state_dir"])
        atomic_write(d5_state / "previous", (previous + "\n").encode())
        atomic_write(d5_state / "current", (f"{sha} {digest}\n").encode())

    def ensure_no_d5_pending(self) -> None:
        if Path(self.c["d5_pending_marker"]).exists():
            raise DeployError("D5 deployment has a pending marker; operator recovery required")

    def check_qualification_resources(self) -> None:
        """Fail closed before disposable deployment if storage or broker is unhealthy."""
        if self.c.get("qualification_mode") is not True:
            return
        try:
            stats = os.statvfs(self.root)
            free_bytes = stats.f_bavail * stats.f_frsize
            free_inodes = stats.f_favail
            alarms = self.run(["rabbitmq-diagnostics", "-q", "alarms"], check=False, timeout=10)
        except (OSError, subprocess.SubprocessError) as error:
            raise DeployError("qualification resource checks unavailable") from error
        if free_bytes < 5 * 1024**3 or free_inodes < 10000:
            raise DeployError(f"qualification deployment storage insufficient: free_bytes={free_bytes} free_inodes={free_inodes}")
        if alarms.returncode or "no alarms" not in (alarms.stdout + alarms.stderr).lower():
            raise DeployError("qualification broker alarm or alarm status unavailable")

    def read_state(self, pending: bool = False) -> dict | None:
        path = self.pending_path if pending else self.state_path
        try:
            state = json.loads(path.read_text())
        except FileNotFoundError:
            return None
        if not isinstance(state, dict):
            raise DeployError("invalid persistent deployment state; operator recovery required")
        return state

    def set_phase(self, state: dict, phase: str) -> None:
        state["phase"] = phase
        state["updated_at"] = int(time.time())
        self.save_state(state, pending=True)

    def atomic_link(self, target: Path, link: Path) -> None:
        link.parent.mkdir(parents=True, exist_ok=True)
        tmp = link.with_name(f".{link.name}.{os.getpid()}.tmp")
        try:
            tmp.unlink(missing_ok=True)
            tmp.symlink_to(target)
            os.replace(tmp, link)
        finally:
            tmp.unlink(missing_ok=True)

    def unit(self, name: str, action: str, check: bool = True) -> None:
        self.run(["systemctl", action, name], check=check)

    def probe(self, url: str) -> bool:
        try:
            with urlopen(url, timeout=float(self.c.get("probe_timeout", 2))) as response:
                body = response.read(65536)
                if response.status != 200:
                    return False
                if url.endswith("/api/health/ready"):
                    return b'"status":"ready"' in body or b'"status": "ready"' in body
                return True
        except (OSError, URLError, TimeoutError):
            return False

    def wait_ready(self, api_port: int, web_port: int, public: bool = False, start_clock: float | None = None) -> dict:
        deadline = time.monotonic() + float(self.c.get("readiness_timeout", 45))
        started = time.monotonic() if start_clock is None else start_clock
        api_ready = web_ready = None
        api = f"http://127.0.0.1:{api_port}/api/health/ready"
        web = f"http://127.0.0.1:{web_port}/"
        while time.monotonic() < deadline:
            now = time.monotonic()
            if api_ready is None and self.probe(api):
                api_ready = now
            if web_ready is None and self.probe(web):
                web_ready = now
            if api_ready is not None and web_ready is not None:
                if not public or (self.probe(self.c["public_base_url"] + "/api/health/ready") and self.probe(self.c["public_base_url"] + "/")):
                    return {"api_ready_seconds": round(api_ready - started, 3), "web_ready_seconds": round(web_ready - started, 3), "total_ready_seconds": round(time.monotonic() - started, 3)}
            time.sleep(0.25)
        raise DeployError("readiness deadline exceeded")

    def verify_release(self, sha: str, allow_legacy: bool = False) -> tuple[Path, str]:
        if not SHA_RE.fullmatch(sha):
            raise DeployError("release SHA must be 40 lowercase hexadecimal characters")
        release = self.root / sha
        if release.is_symlink() or not release.is_dir() or release.resolve().parent != self.root:
            raise DeployError("release path is not an immutable directory under RELEASE_ROOT")
        release_stat = release.stat()
        if release_stat.st_uid != 0 or release_stat.st_mode & 0o022:
            raise DeployError("release directory ownership or permissions are unsafe")
        marker = release / ".artifact-sha256"
        if marker.is_symlink() or not marker.is_file():
            raise DeployError("release artifact digest marker missing")
        marker_stat = marker.stat()
        if marker_stat.st_uid != 0 or marker_stat.st_mode & 0o222:
            raise DeployError("release artifact digest marker is writable")
        digest = marker.read_text().strip()
        if not DIGEST_RE.fullmatch(digest):
            raise DeployError("invalid release artifact digest")
        manifest_path = release / ".release.json"
        manifest_stat = manifest_path.stat()
        if manifest_path.is_symlink() or manifest_stat.st_uid != 0 or manifest_stat.st_mode & 0o022:
            raise DeployError("release manifest ownership or permissions are unsafe")
        manifest = json.loads(manifest_path.read_text())
        if manifest.get("sha") != sha:
            raise DeployError("release manifest source SHA mismatch")
        if self.c.get("qualification_mode") is True:
            marker_path = Path(self.c.get("qualification_mode_marker", "/etc/nasj/qualification-mode"))
            receipt_root = Path(self.c.get("qualification_receipt_dir", "/etc/nasj/qualification-receipts"))
            try:
                marker_stat = marker_path.lstat()
            except FileNotFoundError as error:
                raise DeployError("disposable qualification mode marker missing") from error
            if socket.gethostname() != "nasj-staging" or marker_path.is_symlink() or marker_stat.st_uid != 0 or marker_stat.st_mode & 0o077:
                raise DeployError("qualification mode is restricted to root-owned nasj-staging state")
            auth = receipt_root / sha
            if auth.is_symlink() or not auth.is_file():
                raise DeployError("qualification release receipt missing")
            auth_stat = auth.stat()
            if auth_stat.st_uid != 0 or auth_stat.st_mode & 0o077:
                raise DeployError("qualification receipt must be root-owned and mode 0600")
            receipt = json.loads(auth.read_text())
            if not (
                receipt.get("purpose") == "disposable-ai-p2-source-integration"
                and receipt.get("authorized") is True
                and receipt.get("source_sha") == sha
                and receipt.get("artifact_sha256") == digest
                and receipt.get("website_pr_270_head") == "40e22d8db183c2d447667fc05deb4f14e58acb0b"
                and receipt.get("ai_backend_pr_3_head") == "6c581fc9074d01a816041f8616627a1674a8940c"
            ):
                raise DeployError("qualification source, feature revision, or package digest mismatch")
            return release, digest
        auth = Path(self.c["receipt_dir"]) / sha
        if auth.is_symlink() or not auth.is_file():
            raise DeployError("D5 release authorization receipt missing")
        auth_stat = auth.stat()
        if auth_stat.st_uid != 0 or auth_stat.st_mode & 0o077:
            raise DeployError("D5 receipt must be root-owned and mode 0600")
        receipt = json.loads(auth.read_text())
        if allow_legacy and receipt.get("legacy_release") is True and receipt.get("source_sha") == sha and receipt.get("artifact_sha256") == digest and receipt.get("previously_deployed") is True:
            return release, digest
        enabled = Path(self.c["attested_enabled_marker"])
        try:
            enabled_stat = enabled.lstat()
        except FileNotFoundError as error:
            raise DeployError("D5 attested deployment is not enabled in this disposable host") from error
        if enabled.is_symlink() or enabled_stat.st_uid != 0 or enabled_stat.st_mode & 0o077:
            raise DeployError("D5 attested deployment enable marker is unsafe")
        receipt_age = int(time.time()) - int(receipt.get("verified_at_epoch", 0))
        valid_receipt = (
            receipt.get("source_sha") == sha
            and receipt.get("artifact_sha256") == digest
            and receipt.get("authorized") is True
            and receipt.get("attestation_verified") is True
            and receipt.get("replay_protection") is True
            and receipt.get("main_head") == sha
            and receipt.get("source_ref") == "refs/heads/main"
            and receipt.get("workflow") == "wie-challenge/website/.github/workflows/ci.yml"
            and receipt.get("run_status") == "completed"
            and receipt.get("run_conclusion") == "success"
            and receipt.get("run_event") == "push"
            and receipt.get("run_branch") == "main"
            and 0 <= receipt_age <= int(self.c.get("receipt_max_age_seconds", 900))
            and bool(receipt.get("workflow_run"))
            and bool(receipt.get("workflow_attempt"))
            and bool(receipt.get("artifact_id"))
        )
        if not valid_receipt:
            raise DeployError("D5 authorization, provenance, digest, or replay receipt mismatch")
        return release, digest

    def claim_provenance(self, sha: str, digest: str, active_state: dict) -> bool:
        claims = Path(self.c["claims_dir"])
        claims.mkdir(parents=True, exist_ok=True)
        claim = claims / sha
        if claim.exists():
            current_slot = active_state.get("active_slot")
            if current_slot and active_state.get("releases", {}).get(current_slot) == sha and claim.is_dir() and (claim / "digest").is_file() and (claim / "digest").read_text().strip() == f"sha256:{digest}":
                self.wait_ready(SLOTS[current_slot]["api"], SLOTS[current_slot]["web"], public=True)
                if self.worker_status(current_slot):
                    print("DEPLOY_ALREADY_CURRENT")
                    return False
            raise DeployError("PROVENANCE_REPLAY_REJECTED")
        claim.mkdir(mode=0o700)
        atomic_write(claim / "digest", f"sha256:{digest}\n".encode())
        dir_fd = os.open(claims, os.O_DIRECTORY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
        return True

    def check_schema_and_migrations(self, release: Path, sha: str, old_sha: str, digest: str) -> None:
        schema_command = ["runuser", "-u", self.c["runtime_user"], "--", self.c["node_bin"], "--env-file=" + self.c["runtime_env"], str(release / "apps/api/scripts/deploy-check-schema.mjs")]
        result = self.run(schema_command, check=False)
        if result.returncode == 0:
            return
        if result.returncode != 10:
            raise DeployError("schema compatibility check failed")
        approval_path = Path(self.c["approval_dir"]) / sha
        expected = f"expand-contract {old_sha} sha256:{digest}"
        if not approval_path.is_file() or approval_path.is_symlink() or approval_path.read_text().strip() != expected:
            raise DeployError("explicit expand-contract migration approval missing")
        backup_hook = Path(self.c["backup_hook"])
        if not backup_hook.is_file() or not os.access(backup_hook, os.X_OK):
            raise DeployError("verified backup-before-migrate hook missing")
        self.run([str(backup_hook), sha])
        self.run(["runuser", "-u", self.c["migration_user"], "--", self.c["node_bin"], "--env-file=" + self.c["migration_env"], "node_modules/prisma/build/index.js", "migrate", "deploy"], check=True, cwd=release / "apps/api")
        result = self.run(schema_command, check=False)
        if result.returncode:
            raise DeployError("schema remains incompatible after authorized migration")

    def write_slot_env(self, slot: str, release: Path) -> None:
        ports = SLOTS[slot]
        env_dir = Path(self.c["slot_env_dir"])
        env_dir.mkdir(parents=True, exist_ok=True)
        values = {
            f"api-{slot}.env": f"RELEASE_PATH={release}\nAPI_PORT={ports['api']}\nAPI_HOST=127.0.0.1\nRUNTIME_ENV={self.c['runtime_env']}\nNODE_BIN={self.c['node_bin']}\n",
            f"web-{slot}.env": f"RELEASE_PATH={release}\nWEB_PORT={ports['web']}\nAPI_INTERNAL_URL=http://127.0.0.1:{ports['api']}\nNODE_BIN={self.c['node_bin']}\n",
            f"worker-{slot}.env": f"RELEASE_PATH={release}\nRUNTIME_ENV={self.c['runtime_env']}\nNODE_BIN={self.c['node_bin']}\n",
        }
        for name, value in values.items():
            atomic_write(env_dir / name, value.encode())

    def route_file(self, slot: str) -> Path:
        ports = SLOTS[slot]
        path = Path(self.c["route_dir"]) / f"routes-{slot}.conf"
        body = f"upstream nasj_api {{ server 127.0.0.1:{ports['api']} max_fails=1 fail_timeout=2s; keepalive 16; }}\nupstream nasj_web {{ server 127.0.0.1:{ports['web']} max_fails=1 fail_timeout=2s; keepalive 16; }}\n"
        atomic_write(path, body.encode(), 0o644)
        return path

    def nginx(self, args: list[str]) -> None:
        self.run([self.c.get("nginx_bin", "/usr/sbin/nginx"), *args, "-c", self.c["nginx_config"]])

    def nginx_reload_or_start(self) -> None:
        active = self.run(["systemctl", "is-active", "--quiet", self.c.get("nginx_unit", "nasj-bluegreen-nginx.service")], check=False)
        if active.returncode == 0:
            self.nginx(["-s", "reload"])
        else:
            self.unit(self.c.get("nginx_unit", "nasj-bluegreen-nginx.service"), "start")

    def active_nginx_workers(self) -> list[str]:
        master = self.run(["pgrep", "-f", f"nginx: master process.*{re.escape(self.c['nginx_config'])}"], check=False)
        old_workers = []
        for pid in master.stdout.split():
            if pid.isdigit():
                children = self.run(["pgrep", "-P", pid], check=False)
                for child in children.stdout.split():
                    if not child.isdigit():
                        continue
                    try:
                        command = Path(f"/proc/{child}/cmdline").read_bytes()
                    except OSError:
                        continue
                    if command.startswith(b"nginx: worker process"):
                        old_workers.append(child)
        return old_workers

    @staticmethod
    def process_start_ticks(pid: str) -> int | None:
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
            return int(stat[stat.rfind(")") + 2:].split()[19])
        except (OSError, ValueError, IndexError):
            return None

    def drain_diagnostics(self, phase: str, pids: list[str], deadline: float | None = None) -> None:
        """Retain process and socket metadata without request bodies or credentials."""
        workers = []
        for pid in pids:
            if not str(pid).isdigit():
                continue
            try:
                stat = Path(f"/proc/{pid}/stat").read_text()
                fields = stat[stat.rfind(")") + 2:].split()
                workers.append({"pid": int(pid), "state": fields[0], "start_ticks": int(fields[19])})
            except (OSError, ValueError, IndexError):
                workers.append({"pid": int(pid), "gone": True})
        sockets = self.run(["ss", "-Htnp"], check=False, timeout=3)
        # Keep only loopback listener/upstream connections and process IDs.
        lines = [line for line in sockets.stdout.splitlines() if re.search(r"127\.0\.0\.1:(?:8088|3100|3101|3102|3103)\b", line)]
        entry = {"phase": phase, "epoch": time.time(), "remaining_seconds": max(0, deadline - time.monotonic()) if deadline is not None else None, "workers": workers, "sockets": lines}
        path = self.state_dir / "qualification-drain-diagnostics.jsonl"
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "a") as output:
            output.write(json.dumps(entry, sort_keys=True) + "\n")

    def switch_route(self, slot: str, old_workers: list[str] | None = None) -> list[str]:
        old_workers = self.active_nginx_workers() if old_workers is None else old_workers
        route = self.route_file(slot)
        self.atomic_link(route, Path(self.c["nginx_active_link"]))
        self.nginx(["-t"])
        self.nginx_reload_or_start()
        return old_workers

    def worker_status(self, slot: str) -> bool:
        result = self.run(["systemctl", "is-active", "--quiet", f"nasj-worker@{slot}.service"], check=False)
        if result.returncode:
            return False
        state = self.read_state(pending=True) or self.read_state()
        release = Path(self.c["release_root"]) / state["releases"][slot]
        status = self.run([self.c["node_bin"], "--env-file=" + self.c["runtime_env"], str(release / "apps/api/dist/jobs/main.js"), "--status"], check=False)
        return status.returncode == 0

    def stop_worker(self, slot: str) -> None:
        self.unit(f"nasj-worker@{slot}.service", "stop", check=False)
        deadline = time.monotonic() + float(self.c.get("worker_stop_timeout", 25))
        while time.monotonic() < deadline:
            result = self.run(["systemctl", "is-active", "--quiet", f"nasj-worker@{slot}.service"], check=False)
            if result.returncode:
                return
            time.sleep(0.2)
        raise DeployError("old worker did not stop before handover deadline")

    def drain(self, old_slot: str) -> float:
        pending = self.read_state(pending=True) or {}
        old_pids = pending.get("old_nginx_workers", [])
        identities = pending.get("old_nginx_worker_start_ticks", {})
        deadline = time.monotonic() + float(self.c.get("drain_timeout", 30))
        started = time.monotonic()
        last_capture = 0.0
        while time.monotonic() < deadline:
            if time.monotonic() - last_capture >= 1:
                self.drain_diagnostics("draining", old_pids, deadline)
                last_capture = time.monotonic()
            still = []
            for pid in old_pids:
                current = self.process_start_ticks(pid)
                expected = identities.get(str(pid))
                if current is not None and (expected is None or current == expected):
                    still.append(pid)
            if not still:
                self.unit(f"nasj-api@{old_slot}.service", "stop", check=False)
                self.unit(f"nasj-web@{old_slot}.service", "stop", check=False)
                return time.monotonic() - started
            time.sleep(0.25)
        self.drain_diagnostics("drain_failed", old_pids, deadline)
        raise DeployError("old Nginx workers did not drain; old app slot retained")

    def drain_pids(self, pids: list[str], identities: dict[str, int | None] | None = None) -> None:
        deadline = time.monotonic() + float(self.c.get("drain_timeout", 30))
        identities = identities or {}
        last_capture = 0.0
        while time.monotonic() < deadline:
            if time.monotonic() - last_capture >= 1:
                self.drain_diagnostics("rollback_draining", pids, deadline)
                last_capture = time.monotonic()
            if not any((current := self.process_start_ticks(pid)) is not None and (identities.get(pid) is None or current == identities[pid]) for pid in pids):
                return
            time.sleep(0.25)
        self.drain_diagnostics("rollback_drain_failed", pids, deadline)
        raise DeployError("Nginx workers serving the previous slot did not drain")

    def rollback_worker_generations(self, pending: dict) -> tuple[list[str], list[str], dict[str, int | None]]:
        workers = self.active_nginx_workers()
        original = pending.get("old_nginx_worker_start_ticks", {})
        identities = {pid: self.process_start_ticks(pid) for pid in workers}
        draining = [pid for pid in workers if original.get(pid) is None or identities[pid] != original[pid]]
        return workers, draining, {pid: identities[pid] for pid in draining}

    def rollback(self, pending: dict) -> None:
        old_slot = pending["old_slot"]
        new_slot = pending["new_slot"]
        if old_slot not in SLOTS or new_slot not in SLOTS:
            raise DeployError("invalid pending slot state; manual recovery required")
        self.write_slot_env(old_slot, Path(pending["old_release"]))
        self.unit(f"nasj-api@{old_slot}.service", "start")
        self.unit(f"nasj-web@{old_slot}.service", "start")
        self.wait_ready(SLOTS[old_slot]["api"], SLOTS[old_slot]["web"])
        traffic_switched_epoch = None
        drain_seconds = 0.0
        if pending.get("route_changed"):
            # Original workers can finish streams on the restored slot; drain
            # candidate generations before stopping the candidate services.
            workers, draining, identities = self.rollback_worker_generations(pending)
            self.drain_diagnostics("rollback_before_reload", workers)
            self.switch_route(old_slot, draining)
            drain_started = time.monotonic()
            traffic_switched_epoch = time.time()
            self.drain_pids(draining, identities)
            drain_seconds = time.monotonic() - drain_started
        else:
            self.route_file(old_slot)
            self.atomic_link(Path(self.c["route_dir"]) / f"routes-{old_slot}.conf", Path(self.c["nginx_active_link"]))
            self.nginx(["-t"])
            self.nginx_reload_or_start()
            traffic_switched_epoch = time.time()
        self.wait_ready(SLOTS[old_slot]["api"], SLOTS[old_slot]["web"], public=True)
        if pending.get("worker_changed"):
            self.stop_worker(new_slot)
            self.atomic_link(Path(self.c["release_root"]) / pending["old_release"], Path(self.c["current_link"]))
            self.unit(f"nasj-worker@{old_slot}.service", "start")
            if not self.worker_status(old_slot):
                raise DeployError("rollback worker failed to become ready")
        self.unit(f"nasj-api@{new_slot}.service", "stop", check=False)
        self.unit(f"nasj-web@{new_slot}.service", "stop", check=False)
        self.save_state({"active_slot": old_slot, "releases": pending["releases"], "last_result": "rolled_back", "old_release": pending["old_release"], "candidate_release": pending["candidate_release"], "drain_seconds": round(drain_seconds, 3), "traffic_switched_epoch": traffic_switched_epoch})
        old_manifest = json.loads((Path(pending["old_release"]) / ".release.json").read_text())
        old_digest = (Path(pending["old_release"]) / ".artifact-sha256").read_text().strip()
        if self.c.get("qualification_mode") is not True:
            self.save_d5_state(pending["candidate_release"], old_manifest["sha"], old_digest)
        self.pending_path.unlink(missing_ok=True)

    def recover(self) -> None:
        pending = self.read_state(pending=True)
        if not pending:
            state = self.read_state()
            if state and state.get("active_slot") in SLOTS:
                slot = state["active_slot"]
                release = Path(self.c["release_root"]) / state["releases"][slot]
                self.write_slot_env(slot, release)
                self.unit(f"nasj-api@{slot}.service", "start")
                self.unit(f"nasj-web@{slot}.service", "start")
                route = self.route_file(slot)
                self.atomic_link(route, Path(self.c["nginx_active_link"]))
                self.nginx(["-t"])
                self.nginx_reload_or_start()
                self.wait_ready(SLOTS[slot]["api"], SLOTS[slot]["web"], public=True)
                self.atomic_link(Path(self.c["release_root"]) / state["releases"][slot], Path(self.c["current_link"]))
                self.unit(f"nasj-worker@{slot}.service", "start")
                if not self.worker_status(slot):
                    raise DeployError("active worker failed during reboot recovery")
                other = "green" if slot == "blue" else "blue"
                self.unit(f"nasj-api@{other}.service", "stop", check=False)
                self.unit(f"nasj-web@{other}.service", "stop", check=False)
                self.unit(f"nasj-worker@{other}.service", "stop", check=False)
                print(f"RECOVERY_READY slot={slot}")
            return
        print(f"RECOVERY phase={pending.get('phase')}")
        self.rollback(pending)
        print("RECOVERY_ROLLBACK_READY")

    def deploy(self, sha: str) -> None:
        self.ensure_no_d5_pending()
        self.recover()
        self.check_qualification_resources()
        current = self.read_state()
        if not current or current.get("active_slot") not in SLOTS:
            raise DeployError("bootstrap active slot first; refusing an implicit live adoption")
        old_slot = current["active_slot"]
        new_slot = "green" if old_slot == "blue" else "blue"
        release, digest = self.verify_release(sha)
        if not self.claim_provenance(sha, digest, current):
            return
        old_sha = current["releases"].get(old_slot, "")
        self.check_schema_and_migrations(release, sha, old_sha, digest)
        previous_path = Path(self.c["release_root"]) / current["releases"][old_slot]
        self.unit(f"nasj-api@{new_slot}.service", "stop", check=False)
        self.unit(f"nasj-web@{new_slot}.service", "stop", check=False)
        state = {
            "phase": "candidate_starting", "old_slot": old_slot, "new_slot": new_slot,
            "old_release": str(previous_path), "candidate_release": str(release),
            "releases": {**current["releases"], new_slot: sha}, "route_changed": False,
            "worker_changed": False, "candidate_sha": sha, "artifact_sha256": digest,
        }
        self.save_state(state, pending=True)
        self.write_slot_env(new_slot, release)
        try:
            candidate_started = time.monotonic()
            api_start_call = time.monotonic()
            self.unit(f"nasj-api@{new_slot}.service", "start")
            state["api_start_call_seconds"] = round(time.monotonic() - api_start_call, 3)
            web_start_call = time.monotonic()
            self.unit(f"nasj-web@{new_slot}.service", "start")
            state["web_start_call_seconds"] = round(time.monotonic() - web_start_call, 3)
            ready_times = self.wait_ready(SLOTS[new_slot]["api"], SLOTS[new_slot]["web"], start_clock=candidate_started)
            state["candidate_api_ready_seconds"] = ready_times["api_ready_seconds"]
            state["candidate_web_ready_seconds"] = ready_times["web_ready_seconds"]
            state["candidate_readiness_seconds"] = ready_times["total_ready_seconds"]
            self.set_phase(state, "candidate_ready")
            state["old_nginx_workers"] = self.active_nginx_workers()
            state["old_nginx_worker_start_ticks"] = {pid: self.process_start_ticks(pid) for pid in state["old_nginx_workers"]}
            self.drain_diagnostics("before_reload", state["old_nginx_workers"])
            state["route_changed"] = True
            self.set_phase(state, "routing")
            traffic_started = time.monotonic()
            self.switch_route(new_slot, state["old_nginx_workers"])
            state["traffic_switched_epoch"] = time.time()
            self.set_phase(state, "traffic_switched")
            self.wait_ready(SLOTS[new_slot]["api"], SLOTS[new_slot]["web"], public=True)
            state["traffic_switch_seconds"] = round(time.monotonic() - traffic_started, 3)
            state["worker_changed"] = True
            state["worker_handover_started_epoch"] = time.time()
            self.set_phase(state, "worker_handover")
            self.stop_worker(old_slot)
            state["old_worker_stopped_epoch"] = time.time()
            self.set_phase(state, "worker_stopped")
            self.atomic_link(release, Path(self.c["current_link"]))
            self.unit(f"nasj-worker@{new_slot}.service", "start")
            state["new_worker_started_epoch"] = time.time()
            state["worker_changed"] = True
            self.set_phase(state, "worker_started")
            if not self.worker_status(new_slot):
                raise DeployError("candidate worker readiness failed")
            state["new_worker_ready_epoch"] = time.time()
            drain_seconds = self.drain(old_slot)
            state["drain_seconds"] = round(drain_seconds, 3)
            state["phase"] = "complete"
            state["active_slot"] = new_slot
            state["releases"] = {**current["releases"], new_slot: sha}
            state["last_result"] = "deployed"
            self.save_state(state)
            if self.c.get("qualification_mode") is not True:
                self.save_d5_state(str(previous_path), sha, digest)
            self.pending_path.unlink(missing_ok=True)
            print(f"DEPLOY_READY slot={new_slot} sha={sha} drain_seconds={state['drain_seconds']}")
        except Exception:
            try:
                self.rollback(state)
                print("ROLLBACK_READY")
            except Exception as rollback_error:
                print(f"ROLLBACK_FAILED: {rollback_error}", file=sys.stderr)
            raise

    def bootstrap(self, slot: str, sha: str) -> None:
        self.ensure_no_d5_pending()
        if slot not in SLOTS:
            raise DeployError("slot must be blue or green")
        if self.read_state() or self.read_state(pending=True):
            raise DeployError("state already exists; bootstrap is one-time only")
        release, _ = self.verify_release(sha, allow_legacy=True)
        self.write_slot_env(slot, release)
        service_started = time.monotonic()
        api_start_call = time.monotonic()
        self.unit(f"nasj-api@{slot}.service", "start")
        api_call_seconds = round(time.monotonic() - api_start_call, 3)
        web_start_call = time.monotonic()
        self.unit(f"nasj-web@{slot}.service", "start")
        web_call_seconds = round(time.monotonic() - web_start_call, 3)
        ready_times = self.wait_ready(SLOTS[slot]["api"], SLOTS[slot]["web"], start_clock=service_started)
        self.switch_route(slot)
        self.wait_ready(SLOTS[slot]["api"], SLOTS[slot]["web"], public=True)
        self.atomic_link(release, Path(self.c["current_link"]))
        legacy_worker = self.c.get("legacy_worker_unit", "nasj-worker.service")
        self.unit(legacy_worker, "stop", check=False)
        if self.run(["systemctl", "is-active", "--quiet", legacy_worker], check=False).returncode == 0:
            raise DeployError("legacy worker still active; refusing duplicate worker ownership")
        self.unit(f"nasj-worker@{slot}.service", "start")
        state = {"active_slot": slot, "releases": {slot: sha}, "last_result": "bootstrapped", "api_start_call_seconds": api_call_seconds, "web_start_call_seconds": web_call_seconds, "api_ready_seconds": ready_times["api_ready_seconds"], "web_ready_seconds": ready_times["web_ready_seconds"]}
        self.save_state(state)
        self.save_d5_state(str(release), sha, (release / ".artifact-sha256").read_text().strip())
        print(f"BOOTSTRAP_READY slot={slot} sha={sha}")


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: blue-green-prototype.py CONFIG {bootstrap SLOT SHA|deploy SHA|recover|rollback}", file=sys.stderr)
        return 2
    try:
        config = load_config(Path(sys.argv[1]))
        controller = Controller(config)
        command = sys.argv[2]
        if command == "bootstrap" and len(sys.argv) == 5:
            controller.bootstrap(sys.argv[3], sys.argv[4])
        elif command == "deploy" and len(sys.argv) == 4:
            controller.deploy(sys.argv[3])
        elif command == "recover" and len(sys.argv) == 3:
            controller.recover()
        elif command == "rollback" and len(sys.argv) == 3:
            state = controller.read_state()
            if not state or state.get("last_result") != "deployed":
                raise DeployError("no retained successful deployment to roll back")
            old_slot = "green" if state["active_slot"] == "blue" else "blue"
            if old_slot not in state["releases"]:
                raise DeployError("previous release is not available in the retained slot")
            pending = {"old_slot": old_slot, "new_slot": state["active_slot"], "old_release": str(Path(config["release_root"]) / state["releases"][old_slot]), "candidate_release": str(Path(config["release_root"]) / state["releases"][state["active_slot"]]), "releases": state["releases"], "route_changed": True, "worker_changed": True}
            controller.rollback(pending)
            print("ROLLBACK_READY")
        else:
            raise DeployError("invalid command arguments")
        return 0
    except (DeployError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as error:
        print(f"DEPLOYMENT_FAILED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
