"""Pure deterministic daily and weekly personal wellness summary aggregation."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from nasj_ai.schemas.common import StrictModel
from nasj_ai.wellness.summaries.events import WellnessEvent, deduplicate_events

SUMMARY_SCHEMA_VERSION: Literal["1.0.0"] = "1.0.0"
DEFAULT_TIMEZONE = "Africa/Tunis"

DataCompleteness = Literal["complete", "partial", "insufficient_data", "no_reminders"]
SyncStatus = Literal["synced", "partial", "pending", "offline", "unknown"]


class DailyWellnessSummary(StrictModel):
    """Deterministic daily personal wellness summary (never infers rest or productivity)."""

    summary_schema_version: Literal["1.0.0"] = SUMMARY_SCHEMA_VERSION
    summary_date: date
    timezone: str
    wearer_ref: str
    reminder_count: int
    acknowledged_count: int
    snoozed_count: int
    dismissed_count: int
    confirmed_rest_count: int
    valid_sensor_coverage: float | None = None
    data_completeness: DataCompleteness
    sync_status: SyncStatus
    provenance_summary: list[str]
    duplicate_ignored_count: int
    quarantined_conflict_count: int


class WeeklyWellnessSummary(StrictModel):
    """Deterministic weekly aggregation over daily summaries using half-open intervals."""

    summary_schema_version: Literal["1.0.0"] = SUMMARY_SCHEMA_VERSION
    start_date: date
    end_date: date
    timezone: str
    wearer_ref: str
    total_reminders: int
    total_acknowledged: int
    total_snoozed: int
    total_dismissed: int
    total_confirmed_rest: int
    daily_distribution: dict[str, int]
    valid_sensor_coverage: float | None = None
    days_with_data: int
    missing_days: list[str]
    is_partial_week: bool
    daily_summaries: list[DailyWellnessSummary]


def _day_bounds_utc(summary_date: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    start_local = datetime.combine(summary_date, time.min, tzinfo=tz)
    end_local = datetime.combine(summary_date + timedelta(days=1), time.min, tzinfo=tz)
    return start_local, end_local


def aggregate_daily_summary(
    *,
    events: list[WellnessEvent],
    wearer_ref: str,
    summary_date: date,
    timezone_name: str = DEFAULT_TIMEZONE,
) -> DailyWellnessSummary:
    """Aggregate validated wellness events for a single half-open local day [00:00, +1d)."""
    tz = ZoneInfo(timezone_name)
    start_dt, end_dt = _day_bounds_utc(summary_date, tz)

    wearer_events = [e for e in events if e.wearer_ref == wearer_ref]
    dedup = deduplicate_events(wearer_events)
    day_events = [
        e
        for e in dedup.accepted_events
        if start_dt <= e.occurred_at.astimezone(tz) < end_dt and e.validation_state == "valid"
    ]

    rem_cnt = sum(1 for e in day_events if e.event_type == "reminder_issued")
    ack_cnt = sum(1 for e in day_events if e.event_type == "reminder_acknowledged")
    snooze_cnt = sum(1 for e in day_events if e.event_type == "reminder_snoozed")
    dismiss_cnt = sum(1 for e in day_events if e.event_type == "reminder_dismissed")
    # Confirmed rest increments ONLY on explicit confirmed_rest events
    rest_cnt = sum(1 for e in day_events if e.event_type == "confirmed_rest")

    cov_ms = 0
    exp_ms = 0
    for e in day_events:
        if e.event_type == "sensor_availability":
            if e.coverage_ms is not None and e.expected_ms is not None and e.expected_ms > 0:
                cov_ms += e.coverage_ms
                exp_ms += e.expected_ms

    coverage: float | None = round(cov_ms / exp_ms, 6) if exp_ms > 0 else None

    sync_states = {e.sync_status for e in day_events if e.sync_status is not None}
    sync_status: SyncStatus
    if not day_events or not sync_states:
        sync_status = "unknown"
    elif "offline" in sync_states and len(sync_states) == 1:
        sync_status = "offline"
    elif "pending" in sync_states or "partial" in sync_states or len(sync_states) > 1:
        sync_status = "partial"
    elif "synced" in sync_states:
        sync_status = "synced"
    else:
        sync_status = "unknown"

    completeness: DataCompleteness
    if not day_events or (coverage is not None and coverage < 0.25):
        completeness = "insufficient_data"
    elif sync_status in ("partial", "pending", "offline") or (
        coverage is not None and coverage < 0.8
    ):
        completeness = "partial"
    elif rem_cnt == 0:
        completeness = "no_reminders"
    else:
        completeness = "complete"

    return DailyWellnessSummary(
        summary_date=summary_date,
        timezone=timezone_name,
        wearer_ref=wearer_ref,
        reminder_count=rem_cnt,
        acknowledged_count=ack_cnt,
        snoozed_count=snooze_cnt,
        dismissed_count=dismiss_cnt,
        confirmed_rest_count=rest_cnt,
        valid_sensor_coverage=coverage,
        data_completeness=completeness,
        sync_status=sync_status,
        provenance_summary=sorted({e.provenance for e in day_events}),
        duplicate_ignored_count=len(dedup.duplicate_ids),
        quarantined_conflict_count=len(dedup.quarantined_conflicts),
    )


def aggregate_weekly_summary(
    *,
    events: list[WellnessEvent],
    wearer_ref: str,
    start_date: date,
    num_days: int = 7,
    timezone_name: str = DEFAULT_TIMEZONE,
) -> WeeklyWellnessSummary:
    """Aggregate deterministic weekly summary over [start_date, start_date + num_days)."""
    if num_days < 1 or num_days > 7:
        raise ValueError("num_days must be between 1 and 7")
    end_date = start_date + timedelta(days=num_days - 1)
    tz = ZoneInfo(timezone_name)

    wearer_events = [e for e in events if e.wearer_ref == wearer_ref]
    dedup = deduplicate_events(wearer_events)

    dailies: list[DailyWellnessSummary] = []
    missing_days: list[str] = []
    daily_dist: dict[str, int] = {}
    cov_num = 0
    cov_den = 0

    for offset in range(num_days):
        d = start_date + timedelta(days=offset)
        ds = aggregate_daily_summary(
            events=dedup.accepted_events,
            wearer_ref=wearer_ref,
            summary_date=d,
            timezone_name=timezone_name,
        )
        dailies.append(ds)
        d_iso = d.isoformat()
        daily_dist[d_iso] = ds.reminder_count
        if ds.data_completeness == "insufficient_data":
            missing_days.append(d_iso)

        # Accumulate raw coverage denominator across the day
        s_dt, e_dt = _day_bounds_utc(d, tz)
        for ev in dedup.accepted_events:
            if (
                ev.event_type == "sensor_availability"
                and ev.validation_state == "valid"
                and s_dt <= ev.occurred_at.astimezone(tz) < e_dt
                and ev.coverage_ms is not None
                and ev.expected_ms is not None
                and ev.expected_ms > 0
            ):
                cov_num += ev.coverage_ms
                cov_den += ev.expected_ms

    weekly_cov: float | None = round(cov_num / cov_den, 6) if cov_den > 0 else None
    days_with_data = num_days - len(missing_days)

    return WeeklyWellnessSummary(
        start_date=start_date,
        end_date=end_date,
        timezone=timezone_name,
        wearer_ref=wearer_ref,
        total_reminders=sum(d.reminder_count for d in dailies),
        total_acknowledged=sum(d.acknowledged_count for d in dailies),
        total_snoozed=sum(d.snoozed_count for d in dailies),
        total_dismissed=sum(d.dismissed_count for d in dailies),
        total_confirmed_rest=sum(d.confirmed_rest_count for d in dailies),
        daily_distribution=daily_dist,
        valid_sensor_coverage=weekly_cov,
        days_with_data=days_with_data,
        missing_days=missing_days,
        is_partial_week=(num_days < 7 or len(missing_days) > 0),
        daily_summaries=dailies,
    )
