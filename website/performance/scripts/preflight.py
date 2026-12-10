#!/usr/bin/env python3
"""Read-only advanced-runner qualification. It never stops or changes host workloads."""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

GIB = 1024**3


def command(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=8, check=False)
        return {
            "exitCode": result.returncode,
            "stdout": result.stdout.strip(),
            "stderr": result.stderr.strip(),
        }
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"error": type(error).__name__}


def cgroup_limits():
    try:
        relative = next(
            row.split("::", 1)[1] for row in Path("/proc/self/cgroup").read_text().splitlines()
            if row.startswith("0::")
        )
        root = Path("/sys/fs/cgroup") / relative.lstrip("/")
        cpu = (root / "cpu.max").read_text().split()
        memory = (root / "memory.max").read_text().strip()
        quota = None if cpu[0] == "max" else round(int(cpu[0]) / int(cpu[1]), 2)
        memory_bytes = None if memory == "max" else int(memory)
        return {"version": 2, "path": str(root), "cpuQuota": quota, "memoryMaxBytes": memory_bytes}
    except (OSError, StopIteration, ValueError, IndexError):
        return {"version": 1, "cpuQuota": None, "memoryMaxBytes": None}


def budgets():
    keys = {
        "apiCpu": "PERF_API_CPUS",
        "databaseCpu": "PERF_DB_CPUS",
        "k6Cpu": "PERF_K6_CPUS",
        "apiMemoryMb": "PERF_API_MEMORY_MB",
        "databaseMemoryMb": "PERF_DB_MEMORY_MB",
        "k6MemoryMb": "PERF_K6_MEMORY_MB",
    }
    values = {}
    valid = True
    for label, key in keys.items():
        value = os.environ.get(key, "")
        try:
            numeric = float(value)
            minimum = 128 if "Memory" in label else 0.1
            if numeric < minimum or not value.strip():
                raise ValueError
            values[label] = numeric
        except ValueError:
            values[label] = None
            valid = False
    values["totalCpu"] = sum(values[key] for key in ("apiCpu", "databaseCpu", "k6Cpu") if values[key])
    values["totalMemoryBytes"] = int(
        sum(values[key] for key in ("apiMemoryMb", "databaseMemoryMb", "k6MemoryMb") if values[key])
        * 1024**2
    )
    values["valid"] = valid
    return values


def main():
    revision = command(["git", "rev-parse", "HEAD"])
    branch = command(["git", "branch", "--show-current"])
    changes = command(["git", "status", "--porcelain"])
    disk = shutil.disk_usage(Path.cwd())
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
            memory[key] = int(value.split()[0]) * 1024
    running = command(["docker", "--context", "default", "ps", "--no-trunc", "--format", "{{json .}}"])
    containers = [json.loads(line) for line in running.get("stdout", "").splitlines() if line]
    image = command(["docker", "--context", "default", "image", "inspect", "grafana/k6:1.5.0", "--format", "{{.Id}}"])
    cgroup = cgroup_limits()
    resource_budgets = budgets()
    docker_info = command(["docker", "--context", "default", "info", "--format", "{{.CgroupVersion}}"])
    production_target = any(
        os.environ.get(key)
        for key in ("PERF_TARGET_URL", "PRODUCTION_PERF_ORIGIN", "PERF_PRODUCTION_ORIGIN")
    )
    reasons = []
    if (os.cpu_count() or 0) < 8:
        reasons.append("At least 8 logical CPUs are required.")
    if memory.get("MemAvailable", 0) < 32 * GIB:
        reasons.append("At least 32 GiB of available RAM is required.")
    if disk.free < 100 * GIB:
        reasons.append("At least 100 GiB of free disk is required.")
    if os.getloadavg()[0] > (os.cpu_count() or 1) * 0.30:
        reasons.append("One-minute host load is above 30% of logical CPU capacity.")
    if containers:
        reasons.append("Docker has active containers; isolate the runner without stopping them here.")
    if revision.get("exitCode") != 0 or changes.get("stdout"):
        reasons.append("Candidate must be committed at HEAD with a clean working tree.")
    if cgroup["version"] != 2 or cgroup["cpuQuota"] is None or cgroup["memoryMaxBytes"] is None:
        reasons.append("The runner process must execute inside finite CPU and memory cgroup v2 limits.")
    if not resource_budgets["valid"]:
        reasons.append("All API, database, and k6 CPU and memory budgets must be explicitly set.")
    elif resource_budgets["totalCpu"] > max(1, (os.cpu_count() or 1) - 2):
        reasons.append("Configured CPU budgets exceed host capacity after two CPUs of headroom.")
    elif resource_budgets["totalMemoryBytes"] > memory.get("MemAvailable", 0) * 0.60:
        reasons.append("Configured memory budgets exceed 60% of currently available RAM.")
    if resource_budgets["valid"]:
        if cgroup["cpuQuota"] is not None and cgroup["cpuQuota"] < resource_budgets["apiCpu"]:
            reasons.append("Runner cgroup CPU quota is below the configured API CPU budget.")
        if (
            cgroup["memoryMaxBytes"] is not None
            and cgroup["memoryMaxBytes"] < resource_budgets["apiMemoryMb"] * 1024**2
        ):
            reasons.append("Runner cgroup memory limit is below the configured API memory budget.")
    if docker_info.get("stdout") != "2":
        reasons.append("Docker must use cgroup v2 for database and k6 container limits.")
    if image.get("exitCode") != 0:
        reasons.append("Pinned k6 image is not present locally; advanced runs may not pull images.")
    if production_target:
        reasons.append("A production or external target variable is configured.")
    report = {
        "capturedAt": datetime.now(timezone.utc).isoformat(),
        "revision": revision.get("stdout"),
        "branch": branch.get("stdout"),
        "dirty": bool(changes.get("stdout")),
        "candidate": {"cleanCommittedHead": not bool(changes.get("stdout")) and revision.get("exitCode") == 0},
        "cpu": {
            "logical": os.cpu_count(),
            "model": next(
                (line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                 if line.startswith("model name")),
                None,
            ),
            "loadAverage": os.getloadavg(),
            "topProcesses": command(["ps", "-eo", "pid,pcpu,pmem,rss,comm", "--sort=-pcpu"]),
        },
        "memoryBytes": memory,
        "disk": {
            "filesystem": command(["df", "-hT", str(Path.cwd())]),
            "availableBytes": disk.free,
            "totalBytes": disk.total,
        },
        "docker": {"cgroupVersion": docker_info, "runningContainers": running},
        "containers": containers,
        "cgroup": cgroup,
        "resourceBudgets": resource_budgets,
        "loadGenerator": {"k6Image": image},
        "productionIsolation": {
            "targetPolicy": "explicit IPv4 loopback origins only",
            "productionTargetConfigured": production_target,
            "productionNetworkRequested": False,
        },
        "qualification": {"eligible": not reasons, "reasons": reasons},
    }
    if len(sys.argv) > 1:
        target = Path(sys.argv[1])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
