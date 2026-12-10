#!/usr/bin/env python3
"""Replay aggregate-only synthetic model-monitoring scenarios; no live service is contacted."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from nasj_ai.mlops.operational_monitoring import (
    OperationalSnapshot,
    assess_operational_health,
)

SCENARIOS = {
    "stable": OperationalSnapshot(model_active=True, inferences=1000),
    "invalid_features": OperationalSnapshot(
        model_active=True,
        inferences=100,
        inference_errors=10,
        invalid_sensor_samples=30,
        sensor_samples=100,
    ),
    "excessive_anomaly_alerts": OperationalSnapshot(
        model_active=True,
        inferences=1000,
        anomaly_alerts_per_hour=40,
    ),
    "inference_failure_and_latency": OperationalSnapshot(
        model_active=True,
        inferences=100,
        inference_errors=20,
        inference_latency_p95_ms=600,
    ),
    "resource_exhaustion": OperationalSnapshot(
        model_active=True,
        inferences=100,
        inference_cpu_p95_ms=700,
        model_rss_mib=800,
    ),
    "compatibility_failure_and_fallback": OperationalSnapshot(
        model_active=True,
        inferences=100,
        compatibility_failures=1,
        fallback_inferences=60,
    ),
}


def replay() -> dict[str, object]:
    reports = {}
    signals_by_scenario: dict[str, set[str]] = {}
    for name, snapshot in SCENARIOS.items():
        report = assess_operational_health(snapshot)
        signals = sorted(alert.signal for alert in report.alerts)
        signals_by_scenario[name] = set(signals)
        reports[name] = {
            "severity": report.severity,
            "signals": signals,
            "model_monitoring_active": report.model_monitoring_active,
        }
    required = {
        "invalid_features": {"inference_error_rate"},
        "excessive_anomaly_alerts": {"anomaly_alerts_per_hour"},
        "inference_failure_and_latency": {"inference_error_rate", "inference_latency_p95_ms"},
        "resource_exhaustion": {"inference_cpu_p95_ms", "model_rss_mib"},
        "compatibility_failure_and_fallback": {"compatibility_failures", "fallback_rate"},
    }
    failures = [
        f"{name} missing {sorted(signals - signals_by_scenario[name])}"
        for name, signals in required.items()
        if not signals <= signals_by_scenario[name]
    ]
    return {
        "schema_version": "nasj.monitoring-offline-replay/1",
        "mode": "offline_synthetic_aggregate_only",
        "live_monitoring_claim": False,
        "personal_data_used": False,
        "scenarios": reports,
        "status": "PASS" if not failures else "FAIL",
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = replay()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "output": str(args.output)}))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
