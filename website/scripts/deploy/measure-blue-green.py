#!/usr/bin/env python3
"""Measure loopback Nginx readiness and service cgroups around a disposable operation."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import urlopen


UNITS = {
    "api_blue": "nasj-api@blue.service",
    "api_green": "nasj-api@green.service",
    "web_blue": "nasj-web@blue.service",
    "web_green": "nasj-web@green.service",
    "worker_blue": "nasj-worker@blue.service",
    "worker_green": "nasj-worker@green.service",
    "nginx": "nasj-bluegreen-nginx.service",
    "postgres": "postgresql@16-main.service",
    "broker": "rabbitmq-server.service",
    "assistant_worker": "nasj-ai-worker.service",
}
PINNED_FILES = {
    "controller_script_path": "controller_script_sha256",
    "candidate_release_path": "candidate_release_sha256",
    "workload_script_path": "workload_script_sha256",
    "http_request_helper_path": "http_request_helper_sha256",
    "assistant_worker_path": "assistant_worker_sha256",
    "assistant_provider_path": "assistant_provider_sha256",
    "accounts_path": "accounts_sha256",
    "database_fixture_path": "database_fixture_sha256",
    "fixture_restore_script_path": "fixture_restore_script_sha256",
    "scheduling_configuration_path": "scheduling_configuration_sha256",
    "resource_policy_script_path": "resource_policy_script_sha256",
    "backup_hook_path": "backup_hook_sha256",
    "backup_config_path": "backup_config_sha256",
    "neon_configuration_path": "neon_configuration_sha256",
    "neon_refresh_script_path": "neon_refresh_script_sha256",
    "backup_verify_script_path": "backup_verify_script_sha256",
    "backup_evidence_script_path": "backup_evidence_script_sha256",
    "backup_retention_script_path": "backup_retention_script_sha256",
    "trial_operation_path": "trial_operation_sha256",
    "host_operation_path": "host_operation_sha256",
    "measurement_script_path": "measurement_script_sha256",
}


def request(url: str, timeout: float) -> tuple[bool, float]:
    started = time.monotonic()
    try:
        with urlopen(url, timeout=timeout) as response:
            body = response.read(32768)
            if response.status != 200:
                return False, (time.monotonic() - started) * 1000
            if url.endswith("/api/health/ready"):
                return (b'"status":"ready"' in body or b'"status": "ready"' in body), (time.monotonic() - started) * 1000
            return True, (time.monotonic() - started) * 1000
    except (OSError, URLError, TimeoutError):
        return False, (time.monotonic() - started) * 1000


def cgroup_path(unit: str) -> Path | None:
    result = subprocess.run(["systemctl", "show", "--property=ControlGroup", "--value", unit], capture_output=True, text=True, timeout=2, check=False)
    group = result.stdout.strip().lstrip("/")
    if result.returncode or not group:
        return None
    path = Path("/sys/fs/cgroup") / group
    return path if path.is_dir() else None


def read_cgroup(path: Path | None) -> tuple[int, int, int, int]:
    if path is None:
        return 0, 0, 0, 0
    try:
        mem = int((path / "memory.current").read_text().strip())
    except (OSError, ValueError):
        mem = 0
    try:
        cpu_line = next(line for line in (path / "cpu.stat").read_text().splitlines() if line.startswith("usage_usec "))
        cpu = int(cpu_line.split()[1])
    except (OSError, ValueError, StopIteration):
        cpu = 0
    try:
        values = dict(line.split() for line in (path / "cpu.stat").read_text().splitlines())
        throttled = int(values.get("throttled_usec", 0))
        nr_throttled = int(values.get("nr_throttled", 0))
    except (OSError, ValueError):
        throttled = nr_throttled = 0
    return mem, cpu, throttled, nr_throttled


def host_cpu_ticks() -> tuple[int, int, int, int]:
    fields = Path("/proc/stat").read_text().splitlines()[0].split()[1:]
    # guest and guest_nice are already included in user and nice.
    values = [int(value) for value in fields[:8]]
    return sum(values), values[3], values[4], values[7]


def pressure(path: str) -> dict | None:
    try:
        parsed = {}
        for line in Path(path).read_text().splitlines():
            parts = line.split()
            parsed[parts[0]] = {key: float(value) if "." in value else int(value) for key, value in (item.split("=", 1) for item in parts[1:])}
        return parsed
    except (OSError, ValueError):
        return None


def acquire_qualification_lock(lock_path: Path, run_id: str) -> int:
    """Hold a guest-wide exclusive lock for the full measurement and operation."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}", run_id):
        raise ValueError("run ID must be 1-96 safe ASCII letters, digits, dots, underscores, or hyphens")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(lock_path, flags, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise
    owner = {
        "run_id": run_id,
        "pid": os.getpid(),
        "started_epoch": time.time(),
    }
    os.ftruncate(fd, 0)
    os.write(fd, (json.dumps(owner, sort_keys=True) + "\n").encode())
    os.fsync(fd)
    return fd


def adopt_qualification_lock(lock_path: Path, run_id: str, inherited_fd: int) -> int:
    """Reuse a deliberately inherited guest lock without dropping ownership."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}", run_id):
        raise ValueError("invalid qualification run ID")
    path_stat = lock_path.lstat()
    fd_stat = os.fstat(inherited_fd)
    if lock_path.is_symlink() or (path_stat.st_dev, path_stat.st_ino) != (fd_stat.st_dev, fd_stat.st_ino):
        raise ValueError("inherited lock does not match qualification lock path")
    fcntl.flock(inherited_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    writer = os.open(lock_path, os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        writer_stat = os.fstat(writer)
        if (writer_stat.st_dev, writer_stat.st_ino) != (fd_stat.st_dev, fd_stat.st_ino):
            raise ValueError("qualification lock changed during handoff")
        os.ftruncate(writer, 0)
        os.write(writer, (json.dumps({"run_id": run_id, "pid": os.getpid(), "started_epoch": time.time()}, sort_keys=True) + "\n").encode())
        os.fsync(writer)
    finally:
        os.close(writer)
    return inherited_fd


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_run_manifest(path: Path, run_id: str) -> tuple[dict, bytes, dict[str, str]]:
    raw = path.read_bytes()
    manifest = json.loads(raw)
    required = {"run_id", "controller_revision", "candidate_release", *PINNED_FILES, *PINNED_FILES.values()}
    missing = sorted(key for key in required if not manifest.get(key))
    if missing:
        raise ValueError(f"run manifest is missing pinned fields: {', '.join(missing)}")
    if manifest["run_id"] != run_id:
        raise ValueError("run ID does not match the pinned run manifest")
    observed = {}
    for path_key, digest_key in PINNED_FILES.items():
        expected = manifest[digest_key]
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ValueError(f"{digest_key} must be a lowercase SHA-256 digest")
        observed[digest_key] = sha256_file(Path(manifest[path_key]))
        if observed[digest_key] != expected:
            raise ValueError(f"pinned file changed before measurement: {path_key}")
    return manifest, raw, observed


def changed_pins(manifest_path: Path, original_manifest: bytes, manifest: dict) -> list[str]:
    changed = []
    if manifest_path.read_bytes() != original_manifest:
        changed.append("run_manifest")
    for path_key, digest_key in PINNED_FILES.items():
        try:
            actual = sha256_file(Path(manifest[path_key]))
        except OSError:
            actual = None
        if actual != manifest[digest_key]:
            changed.append(path_key)
    return changed


def process_snapshot() -> dict[tuple[int, int], dict]:
    """Capture CPU counters for processes in the instrumented service units."""
    unit_labels = {unit: label for label, unit in UNITS.items()}
    processes = {}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            stat_text = (proc / "stat").read_text()
            close = stat_text.rfind(")")
            name = stat_text[stat_text.find("(") + 1:close]
            fields = stat_text[close + 1:].split()
            cgroups = (proc / "cgroup").read_text()
        except (OSError, ValueError):
            continue
        matched = next(((unit, unit_labels[unit]) for unit in unit_labels if any(unit in line for line in cgroups.splitlines())), None)
        if matched:
            unit_name, label = matched
        else:
            unit_name = next((line.split("::", 1)[1] for line in cgroups.splitlines() if "::" in line), "unified")
            label = "other:" + (unit_name.rstrip("/").split("/")[-1] or "root")
        if len(fields) <= 19:
            continue
        try:
            pid = int(proc.name)
            start_ticks = int(fields[19])
            cpu_ticks = int(fields[11]) + int(fields[12])
        except ValueError:
            continue
        processes[(pid, start_ticks)] = {"pid": pid, "name": name, "unit": label, "cpu_ticks": cpu_ticks}
    return processes


class Sampler:
    def __init__(self, base_url: str, interval: float = 0.25):
        self.base_url = base_url.rstrip("/")
        self.interval = interval
        self.stop_event = threading.Event()
        self.samples = []
        self.readiness = {"api": [], "web": []}
        self.queue_probe_failures = 0
        self.postgres_probe_failures = 0
        self.process_peaks = {}
        # rabbitmqctl starts a short-lived Erlang VM and can itself consume a
        # measurable share of a 2-vCPU qualification guest. Keep queue sampling
        # sparse enough that the monitor does not become the dominant workload.
        self.queue_probe_interval = 30.0
        self.cgroups = {label: cgroup_path(unit) for label, unit in UNITS.items()}

    def loop(self) -> None:
        previous_cpu = {}
        previous_throttled = {}
        previous_nr_throttled = {}
        previous_process_cpu = {}
        previous_time = time.monotonic()
        previous_host_ticks = host_cpu_ticks()
        last_pg = 0.0
        last_pg_count = None
        last_pg_latency_ms = None
        last_queue = 0.0
        queue = None
        cores = max(1, os.cpu_count() or 1)
        while not self.stop_event.is_set():
            started = time.monotonic()
            for kind, path in (("api", "/api/health/ready"), ("web", "/")):
                ok, latency = request(self.base_url + path, 2)
                self.readiness[kind].append({"ts": time.time(), "ok": ok, "latency_ms": round(latency, 3)})
            mem, cpu, throttled, nr_throttled = {}, {}, {}, {}
            for label, unit in UNITS.items():
                path = self.cgroups[label]
                if path is None or not path.exists():
                    path = cgroup_path(unit)
                    self.cgroups[label] = path
                mem[label], cpu[label], throttled[label], nr_throttled[label] = read_cgroup(path)
            now = time.monotonic()
            elapsed = max(1e-6, now - previous_time)
            used = sum(max(0, cpu[key] - previous_cpu.get(key, cpu[key])) for key in cpu)
            capacity = elapsed * cores * 1_000_000
            service_cpu_pct = {key: round(100 * max(0, cpu[key] - previous_cpu.get(key, cpu[key])) / capacity, 3) for key in cpu}
            cpu_pct = 100 * used / capacity if previous_cpu else 0
            previous_cpu, previous_time = cpu, now
            current_processes = process_snapshot()
            ticks_per_second = os.sysconf("SC_CLK_TCK")
            process_cpu = []
            for identity, proc in current_processes.items():
                previous_ticks = previous_process_cpu.get(identity)
                if previous_ticks is not None:
                    pct = 100 * max(0, proc["cpu_ticks"] - previous_ticks) / ticks_per_second / (elapsed * cores)
                    if pct > 0:
                        entry = {key: value for key, value in proc.items() if key != "cpu_ticks"}
                        entry["cpu_percent_of_guest_capacity"] = round(pct, 3)
                        process_cpu.append(entry)
                        peak_key = (entry["unit"], entry["name"], entry["pid"])
                        self.process_peaks[peak_key] = max(self.process_peaks.get(peak_key, 0), entry["cpu_percent_of_guest_capacity"])
            previous_process_cpu = {identity: proc["cpu_ticks"] for identity, proc in current_processes.items()}
            host_ticks = host_cpu_ticks()
            total_delta = max(1, host_ticks[0] - previous_host_ticks[0])
            idle_delta = max(0, host_ticks[1] - previous_host_ticks[1])
            iowait_delta = max(0, host_ticks[2] - previous_host_ticks[2])
            steal_delta = max(0, host_ticks[3] - previous_host_ticks[3])
            host_cpu_pct = 100 * max(0, total_delta - idle_delta - iowait_delta - steal_delta) / total_delta
            host_iowait_pct = 100 * iowait_delta / total_delta
            host_steal_pct = 100 * steal_delta / total_delta
            previous_host_ticks = host_ticks
            available = None
            try:
                available = int(next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemAvailable:"))) * 1024
            except (OSError, StopIteration, ValueError):
                pass
            try:
                total_memory = int(next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemTotal:"))) * 1024
            except (OSError, StopIteration, ValueError):
                total_memory = None
            if now - last_pg >= 1:
                pg_started = time.monotonic()
                try:
                    result = subprocess.run(["runuser", "-u", "postgres", "--", "psql", "-XAtq", "-d", "postgres", "-c", "SELECT count(*) FROM pg_stat_activity"], capture_output=True, text=True, timeout=3, check=False)
                except subprocess.TimeoutExpired:
                    result = None
                last_pg_count = int(result.stdout.strip()) if result and result.returncode == 0 and result.stdout.strip().isdigit() else None
                if last_pg_count is None:
                    self.postgres_probe_failures += 1
                last_pg_latency_ms = round((time.monotonic() - pg_started) * 1000, 3)
                last_pg = now
            if now - last_queue >= self.queue_probe_interval:
                try:
                    q = subprocess.run(["rabbitmqctl", "-q", "list_queues", "-p", "nasj-website", "name", "messages_ready", "messages_unacknowledged", "head_message_timestamp"], capture_output=True, text=True, timeout=3, check=False)
                except subprocess.TimeoutExpired:
                    self.queue_probe_failures += 1
                    q = None
                if q and q.returncode == 0:
                    queue = None
                    for line in q.stdout.splitlines():
                        parts = line.split("\t")
                        if parts and parts[0] == "nasouj.chat.v1" and len(parts) >= 3:
                            try:
                                head_ts = float(parts[3]) if len(parts) > 3 and parts[3] else None
                            except ValueError:
                                head_ts = None
                            queue = {"ready": int(parts[1]), "unacknowledged": int(parts[2]), "head_message_timestamp": head_ts, "oldest_ready_message_age_seconds": max(0, time.time() - head_ts / 1000) if head_ts and head_ts > 1e12 else (max(0, time.time() - head_ts) if head_ts else None)}
                elif q:
                    self.queue_probe_failures += 1
                last_queue = now
            self.samples.append({
                "ts": time.time(),
                "cpu_total_pct": round(cpu_pct, 2),
                "cpu_total_pct_of_guest_capacity": round(cpu_pct, 2),
                "cpu_host_pct_of_guest_capacity": round(host_cpu_pct, 2),
                "cpu_iowait_pct_of_guest_capacity": round(host_iowait_pct, 2),
                "cpu_steal_pct_of_guest_capacity": round(host_steal_pct, 2),
                "mem_available_bytes": available,
                "mem_total_bytes": total_memory,
                "memory_pressure": pressure("/proc/pressure/memory"),
                "io_pressure": pressure("/proc/pressure/io"),
                "cpu_pressure": pressure("/proc/pressure/cpu"),
                "postgres_connections": last_pg_count,
                "postgres_probe_latency_ms": last_pg_latency_ms,
                "assistant_queue": queue,
                "process_cpu": process_cpu,
                "cgroups": {key: {"memory_bytes": mem[key], "cpu_usage_usec": cpu[key], "cpu_throttled_usec": throttled[key], "nr_throttled": nr_throttled[key], "cpu_percent_of_guest_capacity": service_cpu_pct[key]} for key in UNITS},
            })
            sample = self.samples[-1]
            for key in UNITS:
                sample["cgroups"][key]["cpu_throttled_usec_delta"] = max(0, throttled[key] - previous_throttled.get(key, throttled[key]))
                sample["cgroups"][key]["nr_throttled_delta"] = max(0, nr_throttled[key] - previous_nr_throttled.get(key, nr_throttled[key]))
            previous_throttled, previous_nr_throttled = throttled, nr_throttled
            self.stop_event.wait(max(0, self.interval - (time.monotonic() - started)))

    def report(self) -> dict:
        api_latency = [x["latency_ms"] for x in self.readiness["api"] if x["ok"]]
        web_latency = [x["latency_ms"] for x in self.readiness["web"] if x["ok"]]
        def percentile95(values: list[float]) -> float | None:
            if not values:
                return None
            ordered = sorted(values)
            index = 0.95 * (len(ordered) - 1)
            low = int(index)
            high = min(low + 1, len(ordered) - 1)
            return round(ordered[low] + (ordered[high] - ordered[low]) * (index - low), 3)
        max_memory = {}
        max_service_cpu = {}
        throttle_usec = {}
        throttle_count = {}
        for sample in self.samples:
            for unit, values in sample["cgroups"].items():
                max_memory[unit] = max(max_memory.get(unit, 0), values["memory_bytes"])
                max_service_cpu[unit] = max(max_service_cpu.get(unit, 0), values["cpu_percent_of_guest_capacity"])
                throttle_usec[unit] = throttle_usec.get(unit, 0) + values.get("cpu_throttled_usec_delta", 0)
                throttle_count[unit] = throttle_count.get(unit, 0) + values.get("nr_throttled_delta", 0)
        pg_latency = [x["postgres_probe_latency_ms"] for x in self.samples if x["postgres_probe_latency_ms"] is not None]
        ready_queue = [x["assistant_queue"]["ready"] for x in self.samples if x["assistant_queue"]]
        unack_queue = [x["assistant_queue"]["unacknowledged"] for x in self.samples if x["assistant_queue"]]
        oldest_age = [x["assistant_queue"]["oldest_ready_message_age_seconds"] for x in self.samples if x["assistant_queue"] and x["assistant_queue"]["oldest_ready_message_age_seconds"] is not None]
        def p95(values: list[float]) -> float | None:
            if not values:
                return None
            ordered = sorted(values)
            return round(ordered[min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))], 3)
        return {
            "duration_seconds": round(self.samples[-1]["ts"] - self.samples[0]["ts"], 3) if len(self.samples) > 1 else 0,
            "samples": self.samples,
            "readiness": self.readiness,
            "summary": {
                "peak_combined_cpu_percent_of_guest": max((x["cpu_total_pct"] for x in self.samples), default=0),
                "peak_guest_cpu_percent_of_total_vcpu_capacity": max((x["cpu_host_pct_of_guest_capacity"] for x in self.samples), default=0),
                "peak_guest_iowait_percent_of_total_vcpu_capacity": max((x["cpu_iowait_pct_of_guest_capacity"] for x in self.samples), default=0),
                "peak_guest_steal_percent_of_total_vcpu_capacity": max((x["cpu_steal_pct_of_guest_capacity"] for x in self.samples), default=0),
                "peak_service_cpu_percent_of_guest_capacity": max_service_cpu,
                "top_process_cpu_peaks": [
                    {"unit": unit, "name": name, "pid": pid, "peak_cpu_percent_of_guest_capacity": peak}
                    for (unit, name, pid), peak in sorted(self.process_peaks.items(), key=lambda item: item[1], reverse=True)[:20]
                ],
                "peak_combined_cgroup_memory_bytes": max((sum(values["memory_bytes"] for values in sample["cgroups"].values()) for sample in self.samples), default=0),
                "peak_cgroup_memory_bytes": max_memory,
                "peak_guest_memory_used_bytes": max(((x["mem_total_bytes"] or 0) - (x["mem_available_bytes"] or 0) for x in self.samples), default=0),
                "guest_memory_total_bytes": next((x["mem_total_bytes"] for x in self.samples if x["mem_total_bytes"]), None),
                "max_postgres_connections": max((x["postgres_connections"] or 0 for x in self.samples), default=0),
                "postgres_probe_failures": self.postgres_probe_failures,
                "postgres_probe_latency_ms_p95": p95(pg_latency),
                "max_assistant_queue_ready": max(ready_queue, default=0),
                "max_assistant_queue_unacknowledged": max(unack_queue, default=0),
                "oldest_ready_message_age_seconds_peak": max(oldest_age, default=0),
                "assistant_queue_probe_failures": self.queue_probe_failures,
                "assistant_queue_probe_interval_seconds": self.queue_probe_interval,
                "cgroup_cpu_throttled_usec_delta": throttle_usec,
                "cgroup_nr_throttled_delta": throttle_count,
                "peak_memory_pressure_some_avg10": max((s["memory_pressure"]["some"]["avg10"] for s in self.samples if s["memory_pressure"]), default=0),
                "peak_io_pressure_some_avg10": max((s["io_pressure"]["some"]["avg10"] for s in self.samples if s["io_pressure"]), default=0),
                "peak_cpu_pressure_some_avg10": max((s["cpu_pressure"]["some"]["avg10"] for s in self.samples if s["cpu_pressure"]), default=0),
                "failed_readiness_probes": {name: sum(not x["ok"] for x in rows) for name, rows in self.readiness.items()},
                "api_ready_latency_ms_p95": percentile95(api_latency),
                "web_ready_latency_ms_p95": percentile95(web_latency),
            },
        }


def qualification_resource_preflight(config: dict) -> dict:
    """Check disposable trial storage and broker alarms before measurement."""
    filesystems = {}
    for label, path in (("release", config["release_root"]), ("postgresql", "/var/lib/postgresql")):
        stats = os.statvfs(path)
        free_bytes = stats.f_bavail * stats.f_frsize
        free_inodes = stats.f_favail
        filesystems[label] = {"free_bytes": free_bytes, "free_inodes": free_inodes}
        if free_bytes < 5 * 1024**3 or free_inodes < 10000:
            raise ValueError(f"{label} filesystem lacks qualification capacity: bytes={free_bytes}, inodes={free_inodes}")
    result = subprocess.run(["rabbitmq-diagnostics", "-q", "alarms"], capture_output=True, text=True, timeout=10, check=False)
    if result.returncode or "no alarms" not in (result.stdout + result.stderr).lower():
        raise ValueError("broker alarm active or alarm state unavailable")
    return {"filesystems": filesystems, "broker_alarms": "none", "checked_epoch": time.time()}


def main() -> int:
    if "--" not in sys.argv[1:]:
        print("usage: measure-blue-green.py CONFIG OUTPUT --run-id ID --manifest PATH [--lock-file PATH] -- COMMAND [ARG ...]", file=sys.stderr)
        return 2
    sep = sys.argv.index("--")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--lock-file", type=Path, default=Path("/run/nasj-bluegreen/qualification.lock"))
    parser.add_argument("--inherited-lock-fd", type=int, help="already-held guest qualification lock descriptor")
    args = parser.parse_args(sys.argv[1:sep])
    path = args.output
    if path.exists():
        print(f"refusing to overwrite existing measurement output: {path}", file=sys.stderr)
        return 2
    try:
        manifest, manifest_bytes, pinned_files = load_run_manifest(args.manifest, args.run_id)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(f"invalid qualification run manifest: {error}", file=sys.stderr)
        return 2
    try:
        lock_fd = (adopt_qualification_lock(args.lock_file, args.run_id, args.inherited_lock_fd)
                   if args.inherited_lock_fd is not None else acquire_qualification_lock(args.lock_file, args.run_id))
    except BlockingIOError:
        print("another qualification measurement owns the guest lock; refusing concurrent run", file=sys.stderr)
        return 75
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    try:
        config = json.loads(args.config.read_text())
        try:
            resource_preflight = qualification_resource_preflight(config)
        except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"qualification resource preflight failed: {error}", file=sys.stderr)
            return 2
        sampler = Sampler(config["public_base_url"])
        started_epoch = time.time()
        thread = threading.Thread(target=sampler.loop, daemon=True)
        thread.start()
        try:
            command = subprocess.run(sys.argv[sep + 1:], check=False)
        finally:
            sampler.stop_event.set()
            thread.join(timeout=5)
        finished_epoch = time.time()
        state_path = Path(config["state_dir"]) / "state.json"
        state = json.loads(state_path.read_text()) if state_path.exists() else None
        changed = changed_pins(args.manifest, manifest_bytes, manifest)
        invalid_reasons = list(changed)
        if command.returncode:
            invalid_reasons.append(f"measurement command exited {command.returncode}")
        output = {
            "run_id": args.run_id,
            "resource_preflight": resource_preflight,
            "controller_revision": manifest["controller_revision"],
            "candidate_release": manifest["candidate_release"],
            "qualification_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "pinned_files": pinned_files,
            "qualification_valid": not invalid_reasons,
            "qualification_invalid_reasons": invalid_reasons,
            "measurement_started_epoch": started_epoch,
            "measurement_finished_epoch": finished_epoch,
            "lock_file": str(args.lock_file),
            "command": sys.argv[sep + 1:],
            "command_exit_code": command.returncode,
            "state": state,
            **sampler.report(),
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x") as result_file:
            result_file.write(json.dumps(output, sort_keys=True) + "\n")
        os.chmod(path, 0o600)
        print(json.dumps({"run_id": args.run_id, "command_exit_code": command.returncode, "qualification_valid": output["qualification_valid"], "summary": output["summary"], "state": state}, sort_keys=True))
        if changed:
            print(f"pinned qualification inputs changed during measurement: {', '.join(changed)}", file=sys.stderr)
            return 86
        return command.returncode
    finally:
        os.close(lock_fd)


if __name__ == "__main__":
    raise SystemExit(main())
