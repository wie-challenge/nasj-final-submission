"""Deterministic canonical daily/weekly summary aggregation (contract 1.1.0).

Semantics are frozen by ``contracts/wellness/v1/SUMMARY-SEMANTICS.md`` and the shared
goldens. Python is authoritative for offline/batch summaries; the website TypeScript
implementation is authoritative for live API summaries. Both must match the goldens.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date as date_type
from datetime import datetime, time, timedelta
from typing import Literal, cast
from zoneinfo import ZoneInfo

from nasj_ai.wellness.canonical.models import (
    CANONICAL_ALGORITHM_VERSION,
    CANONICAL_CONTRACT_RELEASE,
    CANONICAL_DEFAULT_TIMEZONE,
    EventSyncStatus,
    ValidationState,
)

CoverageMethod = Literal["interval_union", "scalar_sum", "mixed", "none"]
DataCompleteness = Literal["complete", "partial", "insufficient_data", "no_reminders"]
SummarySyncStatus = Literal["synced", "pending", "partial", "offline", "unknown"]
Provenance = Literal["physical", "simulated", "research"]


@dataclass(frozen=True)
class AggregatableEvent:
    """Validated event reduced to the fields summary aggregation may use."""

    event_id: str
    event_type: str
    wearer_ref: str
    occurred_at: datetime
    device_seq: int
    provenance: Provenance
    validation_state: ValidationState
    sync_status: EventSyncStatus | None = None
    reminder_id: str | None = None
    coverage_ms: int | None = None
    expected_ms: int | None = None
    interval_start_at: datetime | None = None
    interval_end_at: datetime | None = None


def _round_six(value: float) -> float:
    return math.floor(value * 1_000_000 + 0.5) / 1_000_000


def _as_int(value: object) -> int:
    """Narrow a summary mapping value that is structurally an integer."""
    return int(cast(int, value))


def _as_str_list(value: object) -> list[str]:
    """Narrow a summary mapping value that is structurally a list of strings."""
    return cast(list[str], value)


def local_day_bounds(timezone_name: str, summary_date: str) -> tuple[datetime, datetime]:
    """Return the half-open local-day bounds ``[start, end)`` in the declared zone."""
    year, month, day = (int(part) for part in summary_date.split("-"))
    day_value = date_type(year, month, day)
    zone = ZoneInfo(timezone_name)
    start = datetime.combine(day_value, time.min, tzinfo=zone)
    end = datetime.combine(day_value + timedelta(days=1), time.min, tzinfo=zone)
    return start, end


def _merge_intervals(intervals: list[tuple[int, int]]) -> int:
    if not intervals:
        return 0
    ordered = sorted(intervals)
    total = 0
    current_start, current_end = ordered[0]
    for start, end in ordered[1:]:
        if start <= current_end:
            current_end = max(current_end, end)
        else:
            total += max(0, current_end - current_start)
            current_start, current_end = start, end
    return total + max(0, current_end - current_start)


def _epoch_ms(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def aggregate_canonical_daily(
    *,
    events: list[AggregatableEvent],
    wearer_ref: str,
    summary_date: str,
    timezone_name: str = CANONICAL_DEFAULT_TIMEZONE,
    duplicate_ignored_count: int = 0,
    quarantined_conflict_count: int = 0,
    processor_name: str = "ai-backend-python",
) -> dict[str, object]:
    """Aggregate accepted valid events for one half-open local day."""
    day_start, day_end = local_day_bounds(timezone_name, summary_date)
    day_start_ms = _epoch_ms(day_start)
    day_end_ms = _epoch_ms(day_end)
    day_events = [
        event
        for event in events
        if event.wearer_ref == wearer_ref
        and event.validation_state == "valid"
        and day_start <= event.occurred_at.astimezone(day_start.tzinfo) < day_end
    ]
    # Sensor intervals are durations and can cross a local midnight. Keep event counts,
    # sync state and provenance attributed to occurred_at, but clip every overlapping
    # sensor interval into each affected day.
    coverage_events = [
        event
        for event in events
        if event.wearer_ref == wearer_ref
        and event.validation_state == "valid"
        and event.event_type == "sensor_availability"
        and (
            day_start <= event.occurred_at.astimezone(day_start.tzinfo) < day_end
            or (
                event.interval_start_at is not None
                and event.interval_end_at is not None
                and event.interval_start_at.astimezone(day_start.tzinfo) < day_end
                and event.interval_end_at.astimezone(day_start.tzinfo) > day_start
            )
        )
    ]

    reminder_count = 0
    acknowledged_count = 0
    snoozed_count = 0
    dismissed_count = 0
    confirmed_rest_count = 0
    acknowledged_reminders: set[str] = set()
    snoozed_reminders: set[str] = set()
    scalar_covered = 0
    scalar_expected = 0
    covered_intervals: list[tuple[int, int]] = []
    expected_intervals: list[tuple[int, int]] = []

    for event in day_events:
        if event.event_type == "reminder_issued":
            reminder_count += 1
        elif event.event_type == "reminder_acknowledged":
            acknowledged_count += 1
            if event.reminder_id:
                acknowledged_reminders.add(event.reminder_id)
        elif event.event_type == "reminder_snoozed":
            snoozed_count += 1
            if event.reminder_id:
                snoozed_reminders.add(event.reminder_id)
        elif event.event_type == "reminder_dismissed":
            dismissed_count += 1
        elif event.event_type == "confirmed_rest":
            confirmed_rest_count += 1

    for event in coverage_events:
        if event.interval_start_at is not None and event.interval_end_at is not None:
            start = max(day_start_ms, _epoch_ms(event.interval_start_at))
            end = min(day_end_ms, _epoch_ms(event.interval_end_at))
            if end > start:
                expected_intervals.append((start, end))
                duration = end - start
                ratio = 1.0
                if (
                    event.coverage_ms is not None
                    and event.expected_ms is not None
                    and event.expected_ms > 0
                ):
                    ratio = min(1.0, event.coverage_ms / event.expected_ms)
                covered_intervals.append((start, start + math.floor(duration * ratio + 0.5)))
        elif (
            day_start <= event.occurred_at.astimezone(day_start.tzinfo) < day_end
            and event.coverage_ms is not None
            and event.expected_ms is not None
            and event.expected_ms > 0
        ):
            scalar_covered += event.coverage_ms
            scalar_expected += event.expected_ms

    interval_covered = _merge_intervals(covered_intervals)
    interval_expected = _merge_intervals(expected_intervals)
    covered_ms = interval_covered + scalar_covered
    expected_ms = interval_expected + scalar_expected
    if expected_ms == 0:
        method: CoverageMethod = "none"
    elif interval_expected > 0 and scalar_expected > 0:
        method = "mixed"
    elif interval_expected > 0:
        method = "interval_union"
    else:
        method = "scalar_sum"
    valid_sensor_coverage = _round_six(covered_ms / expected_ms) if expected_ms > 0 else None

    sync_states = {event.sync_status for event in day_events if event.sync_status is not None}
    sync_status: SummarySyncStatus
    if len(sync_states) == 1 and "offline" in sync_states:
        sync_status = "offline"
    elif sync_states & {"pending", "partial"} or len(sync_states) > 1:
        sync_status = "partial"
    elif "synced" in sync_states:
        sync_status = "synced"
    else:
        sync_status = "unknown"

    data_completeness: DataCompleteness
    coverage_ratio = valid_sensor_coverage
    if not day_events or (coverage_ratio is not None and coverage_ratio < 0.25):
        data_completeness = "insufficient_data"
    elif sync_status in ("partial", "offline") or (
        coverage_ratio is not None and coverage_ratio < 0.8
    ):
        data_completeness = "partial"
    elif reminder_count == 0:
        data_completeness = "no_reminders"
    else:
        data_completeness = "complete"

    return {
        "summary_schema_version": "1.1.0",
        "summary_date": summary_date,
        "timezone": timezone_name,
        "wearer_ref": wearer_ref,
        "interval_semantics": "half_open_local_day",
        "reminder_count": reminder_count,
        "acknowledged_count": acknowledged_count,
        "distinct_acknowledged_reminders": len(acknowledged_reminders),
        "snoozed_count": snoozed_count,
        "distinct_snoozed_reminders": len(snoozed_reminders),
        "dismissed_count": dismissed_count,
        "confirmed_rest_count": confirmed_rest_count,
        "coverage": {
            "covered_ms": covered_ms,
            "expected_ms": expected_ms,
            "method": method,
        },
        "valid_sensor_coverage": valid_sensor_coverage,
        "data_completeness": data_completeness,
        "sync_status": sync_status,
        "provenance_summary": sorted({event.provenance for event in day_events}),
        "duplicate_ignored_count": duplicate_ignored_count,
        "quarantined_conflict_count": quarantined_conflict_count,
        "processor": {
            "name": processor_name,
            "version": CANONICAL_CONTRACT_RELEASE,
            "algorithm_version": CANONICAL_ALGORITHM_VERSION,
        },
    }


def _add_days(value: str, days: int) -> str:
    year, month, day = (int(part) for part in value.split("-"))
    return (date_type(year, month, day) + timedelta(days=days)).isoformat()


def aggregate_canonical_weekly(
    *,
    events: list[AggregatableEvent],
    wearer_ref: str,
    start_date: str,
    num_days: int = 7,
    period_kind: Literal["calendar_week", "rolling_days"] | None = None,
    timezone_name: str = CANONICAL_DEFAULT_TIMEZONE,
    processor_name: str = "ai-backend-python",
) -> dict[str, object]:
    """Aggregate canonical weekly summary from the sum of daily durations."""
    if num_days < 1 or num_days > 7:
        raise ValueError("num_days must be between 1 and 7")
    kind = period_kind or ("calendar_week" if num_days == 7 else "rolling_days")
    wearer_events = [event for event in events if event.wearer_ref == wearer_ref]
    daily_summaries: list[dict[str, object]] = []
    daily_distribution: dict[str, int] = {}
    missing_days: list[str] = []
    covered_ms = 0
    expected_ms = 0
    provenances: set[str] = set()

    for offset in range(num_days):
        day_value = _add_days(start_date, offset)
        daily = aggregate_canonical_daily(
            events=wearer_events,
            wearer_ref=wearer_ref,
            summary_date=day_value,
            timezone_name=timezone_name,
            processor_name=processor_name,
        )
        daily_summaries.append(daily)
        daily_distribution[day_value] = _as_int(daily["reminder_count"])
        coverage = daily["coverage"]
        assert isinstance(coverage, dict)
        covered_ms += _as_int(coverage["covered_ms"])
        expected_ms += _as_int(coverage["expected_ms"])
        for provenance in _as_str_list(daily["provenance_summary"]):
            provenances.add(provenance)
        if daily["data_completeness"] == "insufficient_data":
            missing_days.append(day_value)

    totals = {
        "total_reminders": sum(_as_int(day["reminder_count"]) for day in daily_summaries),
        "total_acknowledged": sum(_as_int(day["acknowledged_count"]) for day in daily_summaries),
        "total_snoozed": sum(_as_int(day["snoozed_count"]) for day in daily_summaries),
        "total_dismissed": sum(_as_int(day["dismissed_count"]) for day in daily_summaries),
        "total_confirmed_rest": sum(
            _as_int(day["confirmed_rest_count"]) for day in daily_summaries
        ),
    }
    return {
        "summary_schema_version": "1.1.0",
        "period": {
            "kind": kind,
            "start_date": start_date,
            "end_date": _add_days(start_date, num_days - 1),
            "days": num_days,
        },
        "timezone": timezone_name,
        "wearer_ref": wearer_ref,
        **totals,
        "daily_distribution": daily_distribution,
        "coverage": {
            "covered_ms": covered_ms,
            "expected_ms": expected_ms,
            "method": "sum_of_daily_durations",
        },
        "valid_sensor_coverage": (
            _round_six(covered_ms / expected_ms) if expected_ms > 0 else None
        ),
        "days_with_data": num_days - len(missing_days),
        "missing_days": missing_days,
        "is_partial_week": num_days < 7 or bool(missing_days),
        "provenance_summary": sorted(provenances),
        "daily_summaries": daily_summaries,
        "processor": {
            "name": processor_name,
            "version": CANONICAL_CONTRACT_RELEASE,
            "algorithm_version": CANONICAL_ALGORITHM_VERSION,
        },
    }
