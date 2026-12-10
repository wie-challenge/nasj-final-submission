#!/usr/bin/env python3
"""Apply reversible, disposable-only systemd scheduling profiles for NASJ trials."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys


MARKER = Path("/etc/nasj/qualification-mode")
STATE = Path("/var/lib/nasj-bluegreen/state.json")


def run(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, text=True, capture_output=True, check=False, timeout=10)
    if check and result.returncode:
        raise RuntimeError(f"{args[0]} failed with status {result.returncode}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=("baseline", "prioritize-active"))
    args = parser.parse_args()
    if os.geteuid() != 0 or socket.gethostname() != "nasj-staging":
        parser.error("requires root in the nasj-staging disposable guest")
    try:
        marker = MARKER.lstat()
    except FileNotFoundError:
        parser.error("disposable qualification marker is missing")
    if stat.S_ISLNK(marker.st_mode) or marker.st_uid != 0 or stat.S_IMODE(marker.st_mode) & 0o077:
        parser.error("disposable qualification marker must be root-owned and private")
    state = json.loads(STATE.read_text())
    active = state.get("active_slot")
    if active not in ("blue", "green"):
        parser.error("blue-green state has no active slot")
    candidate = "green" if active == "blue" else "blue"

    targets = [
        f"nasj-api@{active}.service", f"nasj-api@{candidate}.service",
        f"nasj-web@{active}.service", f"nasj-web@{candidate}.service",
        "postgresql@16-main.service", "nasj-bluegreen-nginx.service",
        "nasj-backup.service", "rabbitmq-server.service", "nasj-ai-worker.service",
    ]
    slices = sorted({
        run("systemctl", "show", "-p", "Slice", "--value", unit, check=False).stdout.strip()
        for unit in targets if run("systemctl", "show", "-p", "LoadState", "--value", unit, check=False).stdout.strip() == "loaded"
    } - {"", "-", "system.slice"})
    loaded_units = [unit for unit in targets if run("systemctl", "show", "-p", "LoadState", "--value", unit, check=False).stdout.strip() == "loaded"]

    if args.profile == "baseline":
        for unit in loaded_units + slices:
            run("systemctl", "revert", "--runtime", unit)
        result = {"profile": args.profile, "runtime_overrides_removed": loaded_units + slices}
    else:
        active_api_slice = run("systemctl", "show", "-p", "Slice", "--value", f"nasj-api@{active}.service").stdout.strip()
        active_web_slice = run("systemctl", "show", "-p", "Slice", "--value", f"nasj-web@{active}.service").stdout.strip()
        postgres_slice = run("systemctl", "show", "-p", "Slice", "--value", "postgresql@16-main.service").stdout.strip()
        properties = {
            active_api_slice: ["CPUWeight=300", "IOWeight=200"],
            active_web_slice: ["CPUWeight=250", "IOWeight=200"],
            postgres_slice: ["CPUWeight=500", "IOWeight=300"],
            f"nasj-api@{active}.service": ["CPUWeight=500", "IOWeight=300"],
            f"nasj-api@{candidate}.service": ["CPUWeight=50", "IOWeight=50", "CPUQuota=50%"],
            f"nasj-web@{active}.service": ["CPUWeight=500", "IOWeight=300"],
            f"nasj-web@{candidate}.service": ["CPUWeight=50", "IOWeight=50", "CPUQuota=50%"],
            "nasj-bluegreen-nginx.service": ["CPUWeight=300", "IOWeight=200"],
            "nasj-backup.service": ["CPUWeight=20", "IOWeight=20", "CPUQuota=50%"],
            "rabbitmq-server.service": ["CPUWeight=100", "IOWeight=100"],
            "nasj-ai-worker.service": ["CPUWeight=100", "IOWeight=100"],
        }
        applied = {}
        for unit, values in properties.items():
            if unit not in loaded_units and unit not in slices:
                continue
            run("systemctl", "set-property", "--runtime", unit, *values)
            applied[unit] = values
        result = {"profile": args.profile, "applied": applied}

    observed = {}
    for unit in loaded_units + slices:
        fields = run("systemctl", "show", "-p", "Slice", "-p", "CPUWeight", "-p", "IOWeight", "-p", "CPUQuotaPerSecUSec", "-p", "ControlGroup", unit, check=False).stdout.splitlines()
        observed[unit] = dict(line.split("=", 1) for line in fields if "=" in line)
    result.update({"active_slot": active, "candidate_slot": candidate, "io_scheduler": Path("/sys/block/vda/queue/scheduler").read_text().strip(), "observed": observed})
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, json.JSONDecodeError, subprocess.SubprocessError) as error:
        print(f"RESOURCE_POLICY_FAILED: {error}", file=sys.stderr)
        raise SystemExit(1)
