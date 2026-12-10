from __future__ import annotations

import pytest

from nasj_ai.mlops.operational_monitoring import (
    OperationalSnapshot,
    assess_operational_health,
)


def test_healthy_synthetic_wellness_pipeline_has_no_alerts() -> None:
    report = assess_operational_health(
        OperationalSnapshot(
            telemetry_requests=100,
            telemetry_errors=0,
            ingestion_latency_p95_ms=80,
            outbox_pending=0,
            processing_delay_p95_s=2,
            retries=2,
            worker_healthy=True,
            sync_attempts=100,
            sync_failures=1,
            sensor_samples=1000,
            invalid_sensor_samples=5,
            buffer_utilization=0.2,
        )
    )
    assert report.severity == "ok"
    assert report.alerts == ()
    assert report.model_monitoring_active is False


def test_pipeline_failure_scenario_covers_wellness_operational_signals() -> None:
    report = assess_operational_health(
        OperationalSnapshot(
            telemetry_requests=100,
            telemetry_errors=10,
            telemetry_duplicates=15,
            telemetry_rejected=25,
            ingestion_latency_p95_ms=2500,
            outbox_pending=1200,
            processing_delay_p95_s=400,
            retries=50,
            terminal_failures=1,
            worker_healthy=False,
            sync_attempts=100,
            sync_failures=40,
            sensor_samples=100,
            invalid_sensor_samples=30,
            buffer_utilization=0.98,
        )
    )
    signals = {alert.signal for alert in report.alerts}
    assert signals == {
        "ingestion_error_rate",
        "duplicate_rate",
        "rejected_rate",
        "ingestion_latency_p95_ms",
        "outbox_pending",
        "processing_delay_p95_s",
        "retry_count",
        "terminal_failures",
        "worker_health",
        "device_sync_failure_rate",
        "invalid_sensor_rate",
        "buffer_utilization",
    }
    assert report.severity == "critical"
    assert report.model_monitoring_active is False


def test_model_signals_are_omitted_when_no_approved_model_is_active() -> None:
    with pytest.raises(ValueError, match="when no model is active"):
        assess_operational_health(OperationalSnapshot(inferences=3, inference_errors=1))


def test_model_inference_monitoring_is_opt_in_and_aggregate_only() -> None:
    report = assess_operational_health(
        OperationalSnapshot(
            model_active=True,
            inferences=100,
            inference_errors=20,
            inference_latency_p95_ms=600,
        )
    )
    assert report.model_monitoring_active is True
    assert {alert.signal for alert in report.alerts} == {
        "inference_error_rate",
        "inference_latency_p95_ms",
    }
    assert all(
        set(alert.model_dump()) == {"signal", "severity", "value", "threshold"}
        for alert in report.alerts
    )


def test_model_resource_alerts_cover_alert_flood_cpu_memory_fallback_and_compatibility() -> None:
    report = assess_operational_health(
        OperationalSnapshot(
            model_active=True,
            inferences=100,
            fallback_inferences=60,
            compatibility_failures=1,
            inference_errors=5,
            inference_latency_p95_ms=600,
            anomaly_alerts_per_hour=40,
            inference_cpu_p95_ms=700,
            model_rss_mib=800,
        )
    )
    assert report.severity == "critical"
    assert {alert.signal for alert in report.alerts} == {
        "inference_error_rate",
        "inference_latency_p95_ms",
        "anomaly_alerts_per_hour",
        "inference_cpu_p95_ms",
        "model_rss_mib",
        "fallback_rate",
        "compatibility_failures",
    }


def test_fallback_count_cannot_exceed_inference_count() -> None:
    with pytest.raises(ValueError, match="invalid fallback inference counts"):
        assess_operational_health(
            OperationalSnapshot(model_active=True, inferences=2, fallback_inferences=3)
        )


def test_invalid_aggregate_counts_fail_closed() -> None:
    with pytest.raises(ValueError, match="invalid sync failure counts"):
        assess_operational_health(OperationalSnapshot(sync_attempts=2, sync_failures=3))
