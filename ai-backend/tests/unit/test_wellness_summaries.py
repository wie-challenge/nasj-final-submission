"""Unit tests for Phase 5A personal wellness event contracts, summaries, and privacy."""

from __future__ import annotations

import sys
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from nasj_ai.wellness.summaries import (
    WellnessAccessContext,
    WellnessEvent,
    aggregate_daily_summary,
    aggregate_weekly_summary,
    authorize_wearer_summary_access,
    deduplicate_events,
)

TUNIS = ZoneInfo("Africa/Tunis")


def test_event_contract_validation_and_provenance_guards() -> None:
    """Reject naive timestamps, missing reminder_id, unsupported schema, and physical estimates."""
    with pytest.raises(ValidationError):
        WellnessEvent(
            event_id="e1",
            wearer_ref="wearer_01",
            occurred_at=datetime(2026, 12, 1, 10, 0),  # naive datetime!
            device_seq=1,
            event_type="reminder_issued",
            reminder_id="rem_1",
            provenance="simulated",
        )

    with pytest.raises(ValidationError):
        WellnessEvent(
            event_id="e2",
            wearer_ref="wearer_01",
            occurred_at=datetime(2026, 12, 1, 10, 0, tzinfo=TUNIS),
            device_seq=2,
            event_type="reminder_issued",  # missing reminder_id!
            provenance="simulated",
        )

    with pytest.raises(ValidationError):
        WellnessEvent(
            event_id="e3",
            schema_version="2.0.0",
            wearer_ref="wearer_01",
            occurred_at=datetime(2026, 12, 1, 10, 0, tzinfo=TUNIS),
            device_seq=3,
            event_type="confirmed_rest",
            provenance="simulated",
        )

    with pytest.raises(ValidationError, match="disabled for physical"):
        WellnessEvent(
            event_id="e4",
            wearer_ref="wearer_01",
            occurred_at=datetime(2026, 12, 1, 10, 0, tzinfo=TUNIS),
            device_seq=4,
            event_type="activity_estimate",
            provenance="physical",
            model_version="v0.2.0",
            activity_estimate_label="stationary_proxy",
        )


def test_deduplication_conflict_quarantine_and_out_of_order_sync() -> None:
    """Identical duplicates are ignored; conflicting payloads with same ID are quarantined."""
    t0 = datetime(2026, 12, 1, 9, 0, tzinfo=TUNIS)
    ev1 = WellnessEvent(
        event_id="ev_1",
        wearer_ref="w1",
        occurred_at=t0,
        received_at=t0 + timedelta(hours=3),
        device_seq=1,
        event_type="reminder_issued",
        reminder_id="r1",
        provenance="simulated",
        sync_status="synced",
    )
    ev1_dup = ev1.model_copy(update={"received_at": t0 + timedelta(hours=5)})
    ev2_a = WellnessEvent(
        event_id="ev_2",
        wearer_ref="w1",
        occurred_at=t0 + timedelta(minutes=5),
        device_seq=2,
        event_type="reminder_acknowledged",
        reminder_id="r1",
        provenance="simulated",
        sync_status="synced",
    )
    ev2_conflict = ev2_a.model_copy(update={"event_type": "reminder_snoozed"})

    res = deduplicate_events([ev2_a, ev1, ev1_dup, ev2_conflict])
    assert len(res.accepted_events) == 1
    assert res.accepted_events[0].event_id == "ev_1"
    assert res.duplicate_ids == ["ev_1"]
    assert len(res.quarantined_conflicts) == 1


def test_daily_weekly_aggregation_midnight_and_semantics() -> None:
    """Verify half-open midnight bounds, no-reminders vs insufficient_data, and rest semantics."""
    # 2026-12-01 23:30 UTC is 2026-12-02 00:30 Africa/Tunis (UTC+01:00)!
    utc_late = datetime(2026, 12, 1, 23, 30, tzinfo=UTC)
    day1_tunis = datetime(2026, 12, 1, 14, 0, tzinfo=TUNIS)

    events = [
        WellnessEvent(
            event_id="d1_cov",
            wearer_ref="w1",
            occurred_at=day1_tunis,
            device_seq=1,
            event_type="sensor_availability",
            provenance="simulated",
            coverage_ms=3_600_000,
            expected_ms=3_600_000,
            sync_status="synced",
        ),
        WellnessEvent(
            event_id="d1_rem",
            wearer_ref="w1",
            occurred_at=day1_tunis,
            device_seq=2,
            event_type="reminder_issued",
            reminder_id="r1",
            provenance="simulated",
            sync_status="synced",
        ),
        WellnessEvent(
            event_id="d1_ack",
            wearer_ref="w1",
            occurred_at=day1_tunis + timedelta(minutes=1),
            device_seq=3,
            event_type="reminder_acknowledged",
            reminder_id="r1",
            provenance="simulated",
            sync_status="synced",
        ),
        WellnessEvent(
            event_id="d1_est",
            wearer_ref="w1",
            occurred_at=day1_tunis + timedelta(minutes=2),
            device_seq=4,
            event_type="activity_estimate",
            provenance="simulated",
            model_version="v0.2.0",
            activity_estimate_label="stationary_proxy",
            sync_status="synced",
        ),
        WellnessEvent(
            event_id="d2_rem",
            wearer_ref="w1",
            occurred_at=utc_late,  # belongs to 2026-12-02 in Africa/Tunis!
            device_seq=5,
            event_type="reminder_issued",
            reminder_id="r2",
            provenance="simulated",
            sync_status="synced",
        ),
        WellnessEvent(
            event_id="d2_cov",
            wearer_ref="w1",
            occurred_at=utc_late,
            device_seq=6,
            event_type="sensor_availability",
            provenance="simulated",
            coverage_ms=1_800_000,
            expected_ms=3_600_000,
            sync_status="synced",
        ),
    ]

    d1 = aggregate_daily_summary(events=events, wearer_ref="w1", summary_date=date(2026, 12, 1))
    assert d1.reminder_count == 1
    assert d1.acknowledged_count == 1
    # Acknowledgment + stationary_proxy estimate MUST NOT count as confirmed rest!
    assert d1.confirmed_rest_count == 0
    assert d1.valid_sensor_coverage == 1.0
    assert d1.data_completeness == "complete"

    d2 = aggregate_daily_summary(events=events, wearer_ref="w1", summary_date=date(2026, 12, 2))
    assert d2.reminder_count == 1
    assert d2.valid_sensor_coverage == 0.5
    assert d2.data_completeness == "partial"

    d3_empty = aggregate_daily_summary(
        events=events, wearer_ref="w1", summary_date=date(2026, 12, 3)
    )
    assert d3_empty.data_completeness == "insufficient_data"
    assert d3_empty.valid_sensor_coverage is None  # missing != 0.0

    weekly = aggregate_weekly_summary(
        events=events, wearer_ref="w1", start_date=date(2026, 11, 30), num_days=7
    )
    assert weekly.total_reminders == 2
    assert weekly.days_with_data == 2
    assert weekly.is_partial_week is True
    assert len(weekly.missing_days) == 5


def test_privacy_ownership_and_no_heavy_ml_imports() -> None:
    """Commercial roles and cross-user access must be rejected; no torch/kumo imported."""
    ok_ctx = WellnessAccessContext(
        actor_id="wearer_01", actor_role="wearer", explicit_wearer_consent=True
    )
    authorize_wearer_summary_access(ctx=ok_ctx, target_wearer_ref="wearer_01")

    with pytest.raises(PermissionError, match="Cross-user"):
        authorize_wearer_summary_access(ctx=ok_ctx, target_wearer_ref="wearer_02")

    for role in ("buyer", "commercial_org", "pricing_service", "allocation_engine", "analytics_bi"):
        bad_ctx = WellnessAccessContext(
            actor_id="wearer_01",
            actor_role=role,
            explicit_wearer_consent=True,
        )
        with pytest.raises(PermissionError, match="forbidden"):
            authorize_wearer_summary_access(ctx=bad_ctx, target_wearer_ref="wearer_01")

    assert "torch" not in sys.modules
    assert "kumo_anomaly" not in sys.modules
