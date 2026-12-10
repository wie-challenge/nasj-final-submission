"""Privacy-safe synthetic monitoring for operational wellness infrastructure.

This module accepts period aggregates only. It has no database, HTTP, device, wearer, or model
activation integration; application services may wire it only after a separately reviewed design.
The default limits are engineering examples for synthetic qualification, not accepted production
SLOs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from nasj_ai.schemas.common import StrictModel

Severity = Literal["ok", "warn", "critical"]


class OperationalThresholds(StrictModel):
    ingestion_error_warn: float = 0.01
    ingestion_error_critical: float = 0.05
    duplicate_rate_warn: float = 0.10
    duplicate_rate_critical: float = 0.30
    rejected_rate_warn: float = 0.05
    rejected_rate_critical: float = 0.20
    ingestion_latency_p95_warn_ms: float = 500.0
    ingestion_latency_p95_critical_ms: float = 2000.0
    outbox_pending_warn: int = 100
    outbox_pending_critical: int = 1000
    processing_delay_p95_warn_s: float = 30.0
    processing_delay_p95_critical_s: float = 300.0
    retries_warn: int = 10
    retries_critical: int = 100
    terminal_failures_critical: int = 1
    sync_failure_warn: float = 0.10
    sync_failure_critical: float = 0.30
    invalid_sensor_warn: float = 0.05
    invalid_sensor_critical: float = 0.20
    buffer_utilization_warn: float = 0.80
    buffer_utilization_critical: float = 0.95
    inference_error_warn: float = 0.01
    inference_error_critical: float = 0.05
    inference_latency_p95_warn_ms: float = 100.0
    inference_latency_p95_critical_ms: float = 500.0
    anomaly_alerts_per_hour_warn: float = 10.0
    anomaly_alerts_per_hour_critical: float = 30.0
    inference_cpu_p95_warn_ms: float = 100.0
    inference_cpu_p95_critical_ms: float = 500.0
    model_rss_mib_warn: float = 512.0
    model_rss_mib_critical: float = 768.0
    fallback_rate_warn: float = 0.10
    fallback_rate_critical: float = 0.50


@dataclass(frozen=True)
class OperationalSnapshot:
    """Aggregate counters and quantiles for one interval; contains no identifiers or samples."""

    telemetry_requests: int = 0
    telemetry_errors: int = 0
    telemetry_duplicates: int = 0
    telemetry_rejected: int = 0
    ingestion_latency_p95_ms: float | None = None
    outbox_pending: int = 0
    processing_delay_p95_s: float | None = None
    retries: int = 0
    terminal_failures: int = 0
    worker_healthy: bool = True
    sync_attempts: int = 0
    sync_failures: int = 0
    sensor_samples: int = 0
    invalid_sensor_samples: int = 0
    buffer_utilization: float = 0.0
    model_active: bool = False
    inferences: int = 0
    inference_errors: int = 0
    inference_latency_p95_ms: float | None = None
    anomaly_alerts_per_hour: float | None = None
    inference_cpu_p95_ms: float | None = None
    model_rss_mib: float | None = None
    fallback_inferences: int = 0
    compatibility_failures: int = 0


class OperationalAlert(StrictModel):
    signal: str
    severity: Severity
    value: float
    threshold: float


class OperationalReport(StrictModel):
    model_monitoring_active: bool
    severity: Severity
    alerts: tuple[OperationalAlert, ...]


def _ratio(numerator: int, denominator: int, name: str) -> float:
    if denominator < 0 or numerator < 0 or numerator > denominator:
        raise ValueError(f"invalid {name} counts")
    return numerator / denominator if denominator else 0.0


def assess_operational_health(
    snapshot: OperationalSnapshot,
    thresholds: OperationalThresholds | None = None,
) -> OperationalReport:
    """Evaluate aggregate operational telemetry without emitting wearer/device dimensions."""
    t = thresholds or OperationalThresholds()
    _validate_snapshot(snapshot)
    alerts: list[OperationalAlert] = []

    def add(signal: str, value: float, warn: float, critical: float) -> None:
        if value >= warn:
            alerts.append(
                OperationalAlert(
                    signal=signal,
                    severity="critical" if value >= critical else "warn",
                    value=round(value, 6),
                    threshold=warn,
                )
            )

    add(
        "ingestion_error_rate",
        _ratio(snapshot.telemetry_errors, snapshot.telemetry_requests, "telemetry error"),
        t.ingestion_error_warn,
        t.ingestion_error_critical,
    )
    add(
        "duplicate_rate",
        _ratio(snapshot.telemetry_duplicates, snapshot.telemetry_requests, "duplicate telemetry"),
        t.duplicate_rate_warn,
        t.duplicate_rate_critical,
    )
    add(
        "rejected_rate",
        _ratio(snapshot.telemetry_rejected, snapshot.telemetry_requests, "rejected telemetry"),
        t.rejected_rate_warn,
        t.rejected_rate_critical,
    )
    if snapshot.ingestion_latency_p95_ms is not None:
        add(
            "ingestion_latency_p95_ms",
            snapshot.ingestion_latency_p95_ms,
            t.ingestion_latency_p95_warn_ms,
            t.ingestion_latency_p95_critical_ms,
        )
    add("outbox_pending", snapshot.outbox_pending, t.outbox_pending_warn, t.outbox_pending_critical)
    if snapshot.processing_delay_p95_s is not None:
        add(
            "processing_delay_p95_s",
            snapshot.processing_delay_p95_s,
            t.processing_delay_p95_warn_s,
            t.processing_delay_p95_critical_s,
        )
    add("retry_count", snapshot.retries, t.retries_warn, t.retries_critical)
    if snapshot.terminal_failures >= t.terminal_failures_critical:
        alerts.append(
            OperationalAlert(
                signal="terminal_failures",
                severity="critical",
                value=float(snapshot.terminal_failures),
                threshold=float(t.terminal_failures_critical),
            )
        )
    if not snapshot.worker_healthy:
        alerts.append(
            OperationalAlert(signal="worker_health", severity="critical", value=0.0, threshold=1.0)
        )
    add(
        "device_sync_failure_rate",
        _ratio(snapshot.sync_failures, snapshot.sync_attempts, "sync failure"),
        t.sync_failure_warn,
        t.sync_failure_critical,
    )
    add(
        "invalid_sensor_rate",
        _ratio(snapshot.invalid_sensor_samples, snapshot.sensor_samples, "invalid sensor"),
        t.invalid_sensor_warn,
        t.invalid_sensor_critical,
    )
    add(
        "buffer_utilization",
        snapshot.buffer_utilization,
        t.buffer_utilization_warn,
        t.buffer_utilization_critical,
    )

    if snapshot.model_active:
        add(
            "inference_error_rate",
            _ratio(snapshot.inference_errors, snapshot.inferences, "inference error"),
            t.inference_error_warn,
            t.inference_error_critical,
        )
        if snapshot.inference_latency_p95_ms is not None:
            add(
                "inference_latency_p95_ms",
                snapshot.inference_latency_p95_ms,
                t.inference_latency_p95_warn_ms,
                t.inference_latency_p95_critical_ms,
            )
        if snapshot.anomaly_alerts_per_hour is not None:
            add(
                "anomaly_alerts_per_hour",
                snapshot.anomaly_alerts_per_hour,
                t.anomaly_alerts_per_hour_warn,
                t.anomaly_alerts_per_hour_critical,
            )
        if snapshot.inference_cpu_p95_ms is not None:
            add(
                "inference_cpu_p95_ms",
                snapshot.inference_cpu_p95_ms,
                t.inference_cpu_p95_warn_ms,
                t.inference_cpu_p95_critical_ms,
            )
        if snapshot.model_rss_mib is not None:
            add(
                "model_rss_mib",
                snapshot.model_rss_mib,
                t.model_rss_mib_warn,
                t.model_rss_mib_critical,
            )
        add(
            "fallback_rate",
            _ratio(snapshot.fallback_inferences, snapshot.inferences, "fallback inference"),
            t.fallback_rate_warn,
            t.fallback_rate_critical,
        )
        if snapshot.compatibility_failures:
            alerts.append(
                OperationalAlert(
                    signal="compatibility_failures",
                    severity="critical",
                    value=float(snapshot.compatibility_failures),
                    threshold=0.0,
                )
            )

    severity: Severity = max((alert.severity for alert in alerts), key=_severity_rank, default="ok")
    return OperationalReport(
        model_monitoring_active=snapshot.model_active,
        severity=severity,
        alerts=tuple(alerts),
    )


def _validate_snapshot(snapshot: OperationalSnapshot) -> None:
    count_fields = (
        "telemetry_requests",
        "telemetry_errors",
        "telemetry_duplicates",
        "telemetry_rejected",
        "outbox_pending",
        "retries",
        "terminal_failures",
        "sync_attempts",
        "sync_failures",
        "sensor_samples",
        "invalid_sensor_samples",
        "inferences",
        "inference_errors",
        "fallback_inferences",
        "compatibility_failures",
    )
    for field_name in count_fields:
        if getattr(snapshot, field_name) < 0:
            raise ValueError(f"{field_name} cannot be negative")
    _ratio(snapshot.telemetry_errors, snapshot.telemetry_requests, "telemetry error")
    _ratio(snapshot.telemetry_duplicates, snapshot.telemetry_requests, "duplicate telemetry")
    _ratio(snapshot.telemetry_rejected, snapshot.telemetry_requests, "rejected telemetry")
    _ratio(snapshot.sync_failures, snapshot.sync_attempts, "sync failure")
    _ratio(snapshot.invalid_sensor_samples, snapshot.sensor_samples, "invalid sensor")
    _ratio(snapshot.inference_errors, snapshot.inferences, "inference error")
    _ratio(snapshot.fallback_inferences, snapshot.inferences, "fallback inference")
    if not snapshot.model_active and (snapshot.inferences or snapshot.inference_errors):
        raise ValueError("inference counters must be zero when no model is active")
    for field_name in (
        "ingestion_latency_p95_ms",
        "processing_delay_p95_s",
        "inference_latency_p95_ms",
        "anomaly_alerts_per_hour",
        "inference_cpu_p95_ms",
        "model_rss_mib",
    ):
        value = getattr(snapshot, field_name)
        if value is not None and (not math.isfinite(value) or value < 0):
            raise ValueError(f"{field_name} must be finite and non-negative")
    if (
        not math.isfinite(snapshot.buffer_utilization)
        or not 0.0 <= snapshot.buffer_utilization <= 1.0
    ):
        raise ValueError("buffer_utilization must be between 0 and 1")


def _severity_rank(severity: Severity) -> int:
    return {"ok": 0, "warn": 1, "critical": 2}[severity]
