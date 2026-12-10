#!/usr/bin/env python3
"""Generate the shared wellness contract goldens (release 1.1.0).

Run from the docs repository root with the AI-backend source importable::

    PYTHONPATH=../ai-backend/src python3 contracts/wellness/scripts/generate_goldens.py

The script is deterministic: re-running it on unchanged inputs must produce byte-identical
fixtures. Aggregation expectations are produced by the Python canonical implementation; the
TypeScript and C++ implementations must reproduce them from the same inputs.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "v1" / "fixtures"

DEVICE = {
    "device_id": "nasj-sim-001",
    "model": "nasj-wearable-sim",
    "firmware_version": "0.1.0",
    "hardware_revision": "sim-a",
}
WEARER = "wearer-001"
BASE = {
    "event_schema_version": "1.1.0",
    "device": DEVICE,
    "wearer_ref_claimed": WEARER,
    "provenance_claimed": "simulated",
    "boot_id": "boot-2026-10-19",
    "monotonic_ms": 0,
    "sync_status": "synced",
}


def event(
    event_id: str,
    event_type: str,
    occurred_at: str,
    device_seq: int,
    payload: dict[str, Any],
    **overrides: Any,
) -> dict[str, Any]:
    value = {
        "event_id": event_id,
        "event_type": event_type,
        "occurred_at": occurred_at,
        "device_seq": device_seq,
        "event_payload": payload,
        **BASE,
    }
    value.update(overrides)
    return value


REMINDER_PAYLOAD = {
    "reminder_id": "rem-001",
    "reminder_reason": "inactivity",
    "scheduled_at": "2026-10-19T08:00:00+01:00",
}

VALID_EVENTS: dict[str, dict[str, Any]] = {
    "reminder_issued": event(
        "evt-0001",
        "reminder_issued",
        "2026-10-19T08:00:00+01:00",
        10,
        REMINDER_PAYLOAD,
    ),
    "reminder_acknowledged": event(
        "evt-0002",
        "reminder_acknowledged",
        "2026-10-19T08:01:00+01:00",
        11,
        {"reminder_id": "rem-001"},
        received_at="2026-10-19T08:01:30+01:00",
    ),
    "reminder_snoozed": event(
        "evt-0003",
        "reminder_snoozed",
        "2026-10-19T08:05:00+01:00",
        12,
        {"reminder_id": "rem-001", "reminder_reason": "manual"},
    ),
    "reminder_dismissed": event(
        "evt-0004",
        "reminder_dismissed",
        "2026-10-19T08:06:00+01:00",
        13,
        {"reminder_id": "rem-001"},
    ),
    "confirmed_rest": event(
        "evt-0005",
        "confirmed_rest",
        "2026-10-19T10:00:00+01:00",
        14,
        {
            "source": "explicit_user",
            "rest_start_at": "2026-10-19T09:55:00+01:00",
            "rest_end_at": "2026-10-19T10:00:00+01:00",
            "duration_ms": 300000,
        },
    ),
    "sensor_availability": event(
        "evt-0006",
        "sensor_availability",
        "2026-10-19T09:00:00+01:00",
        15,
        {
            "sensor_status": "ok",
            "signal_quality": "good",
            "interval_start_at": "2026-10-19T08:00:00+01:00",
            "interval_end_at": "2026-10-19T09:00:00+01:00",
            "covered_ms": 3600000,
            "expected_ms": 3600000,
            "missing_intervals": 0,
            "sample_rate_hz": 50,
            "sample_rate_unit": "hz",
        },
    ),
    "sensor_unavailable": event(
        "evt-0007",
        "sensor_availability",
        "2026-10-19T10:00:00+01:00",
        16,
        {"sensor_status": "unavailable", "signal_quality": "unknown"},
    ),
    "activity_estimate": event(
        "evt-0008",
        "activity_estimate",
        "2026-10-19T08:00:06+01:00",
        17,
        {
            "label": "walking",
            "model_version": "tinyml-mlp/1.0.0",
            "window_start_at": "2026-10-19T08:00:00+01:00",
            "window_end_at": "2026-10-19T08:00:06+01:00",
            "confidence_bp": 9200,
            "sensors_used": ["accelerometer", "gyroscope"],
        },
    ),
    "device_sync": event(
        "evt-0009",
        "device_sync",
        "2026-10-19T08:10:00+01:00",
        18,
        {
            "sync_status": "synced",
            "pending_events_count": 0,
            "last_sync_at": "2026-10-19T08:10:00+01:00",
        },
    ),
    "physical_reminder": event(
        "evt-0010",
        "reminder_issued",
        "2026-10-19T11:00:00+01:00",
        19,
        {"reminder_id": "rem-002"},
        provenance_claimed="physical",
        wearer_ref_claimed=None,
    ),
}

ACCEPTED_EVENTS = [
    {
        "event": VALID_EVENTS["reminder_acknowledged"],
        "server": {
            "accepted_event_id": "accepted-0001",
            "received_at": "2026-10-19T08:01:31+01:00",
            "accepted_at": "2026-10-19T08:01:32+01:00",
            "node_id": "nasj-node-1",
            "wearer_ref": WEARER,
            "provenance_assigned": "simulated",
            "validation_state": "valid",
            "canonical_digest_sha256": "0" * 64,
            "digest_algorithm": "jcs-sha256",
            "source": "simulator",
            "identity": {
                "wearer_ref_claimed": WEARER,
                "claim_verified": True,
                "verified_by": "simulator_marker",
            },
        },
    }
]

PROCESSING_RESULTS = [
    {
        "result_schema_version": "1.1.0",
        "result_id": "result-0001",
        "event_id": "evt-0001",
        "wearer_ref": WEARER,
        "outcome": "accepted",
        "reason_code": "none",
        "canonical_digest_sha256": "1" * 64,
        "accepted_event_id": "accepted-0001",
        "processor": {"name": "ai-backend-python", "version": "1.1.0"},
        "processed_at": "2026-10-19T08:00:01+01:00",
        "diagnostics": {"detail": "accepted after schema, identity and dedup checks"},
    },
    {
        "result_schema_version": "1.1.0",
        "result_id": "result-0002",
        "event_id": "evt-0001",
        "wearer_ref": WEARER,
        "outcome": "duplicate_ignored",
        "reason_code": "duplicate_identical",
        "canonical_digest_sha256": "1" * 64,
        "accepted_event_id": None,
        "processor": {"name": "ai-backend-python", "version": "1.1.0"},
        "processed_at": "2026-10-19T08:00:02+01:00",
    },
    {
        "result_schema_version": "1.1.0",
        "result_id": "result-0003",
        "event_id": "evt-0002",
        "wearer_ref": WEARER,
        "outcome": "conflict_quarantined",
        "reason_code": "conflicting_payload",
        "canonical_digest_sha256": "2" * 64,
        "accepted_event_id": None,
        "processor": {"name": "ai-backend-python", "version": "1.1.0"},
        "processed_at": "2026-10-19T08:00:03+01:00",
    },
    {
        "result_schema_version": "1.1.0",
        "result_id": "result-0004",
        "event_id": "evt-0003",
        "wearer_ref": WEARER,
        "outcome": "rejected",
        "reason_code": "semantic_invalid",
        "processor": {"name": "ai-backend-python", "version": "1.1.0"},
        "processed_at": "2026-10-19T08:00:04+01:00",
        "diagnostics": {
            "json_pointer": "/event_payload/reminder_id",
            "detail": "reminder_id must reference an issued reminder",
        },
    },
]

DEVICE_STATUS = {
    "status_schema_version": "1.1.0",
    "wearer_ref": WEARER,
    "connection_state": "demonstration_mode",
    "provenance": "simulated",
    "physical_ingestion_enabled": False,
    "sensor_status": "ok",
    "last_sync_at": "2026-10-19T08:10:00+01:00",
    "pending_events_count": 0,
    "generated_at": "2026-10-19T08:11:00+01:00",
    "source": "simulator",
    "note": "Local simulator only. No physical telemetry is collected.",
}

SETTINGS = {
    "settings_schema_version": "1.1.0",
    "wearer_ref": WEARER,
    "timezone": "Africa/Tunis",
    "reminder_interval_ms": 2400000,
    "rest_reset_ms": 60000,
    "cooldown_ms": 300000,
    "provenance": "simulated",
    "synced_to_physical_device": False,
    "consent": {
        "summary_access_allowed": True,
        "collection_enabled": True,
        "sync_enabled": False,
        "research_opt_in": False,
    },
}


def _agg_event(
    event_id: str,
    event_type: str,
    occurred_at: str,
    device_seq: int,
    *,
    provenance: str = "simulated",
    validation_state: str = "valid",
    sync_status: str | None = "synced",
    reminder_id: str | None = None,
    coverage_ms: int | None = None,
    expected_ms: int | None = None,
    interval_start_at: str | None = None,
    interval_end_at: str | None = None,
) -> dict[str, Any]:
    return {
        "event_id": event_id,
        "event_type": event_type,
        "wearer_ref": WEARER,
        "occurred_at": occurred_at,
        "device_seq": device_seq,
        "provenance": provenance,
        "validation_state": validation_state,
        "sync_status": sync_status,
        "reminder_id": reminder_id,
        "coverage_ms": coverage_ms,
        "expected_ms": expected_ms,
        "interval_start_at": interval_start_at,
        "interval_end_at": interval_end_at,
    }


AGGREGATION_CASES: list[dict[str, Any]] = [
    {
        "name": "reminder_lifecycle",
        "kind": "daily",
        "summary_date": "2026-10-19",
        "events": [
            _agg_event("a-1", "reminder_issued", "2026-10-19T08:00:00+01:00", 1, reminder_id="rem-1"),
            _agg_event("a-2", "reminder_acknowledged", "2026-10-19T08:01:00+01:00", 2, reminder_id="rem-1"),
            _agg_event("a-3", "reminder_snoozed", "2026-10-19T08:05:00+01:00", 3, reminder_id="rem-1"),
            _agg_event("a-4", "reminder_acknowledged", "2026-10-19T08:10:00+01:00", 4, reminder_id="rem-1"),
            _agg_event("a-5", "reminder_issued", "2026-10-19T09:00:00+01:00", 5, reminder_id="rem-2"),
            _agg_event("a-6", "reminder_dismissed", "2026-10-19T09:01:00+01:00", 6, reminder_id="rem-2"),
            _agg_event("a-7", "confirmed_rest", "2026-10-19T10:00:00+01:00", 7),
            _agg_event(
                "a-8",
                "sensor_availability",
                "2026-10-19T23:59:00+01:00",
                8,
                coverage_ms=86_400_000,
                expected_ms=86_400_000,
                interval_start_at="2026-10-19T00:00:00+01:00",
                interval_end_at="2026-10-20T00:00:00+01:00",
            ),
        ],
    },
    {
        "name": "overlapping_coverage",
        "kind": "daily",
        "summary_date": "2026-10-19",
        "events": [
            _agg_event(
                "b-1",
                "sensor_availability",
                "2026-10-19T08:00:00+01:00",
                1,
                coverage_ms=3_600_000,
                expected_ms=3_600_000,
                interval_start_at="2026-10-19T08:00:00+01:00",
                interval_end_at="2026-10-19T09:00:00+01:00",
            ),
            _agg_event(
                "b-2",
                "sensor_availability",
                "2026-10-19T08:30:00+01:00",
                2,
                coverage_ms=1_800_000,
                expected_ms=3_600_000,
                interval_start_at="2026-10-19T08:30:00+01:00",
                interval_end_at="2026-10-19T09:30:00+01:00",
            ),
            _agg_event(
                "b-3",
                "sensor_availability",
                "2026-10-19T12:00:00+01:00",
                3,
                coverage_ms=1_000,
                expected_ms=2_000,
            ),
        ],
    },
    {
        "name": "midnight_attribution",
        "kind": "daily-multi",
        "dates": ["2026-10-19", "2026-10-20"],
        "events": [
            _agg_event("c-1", "reminder_issued", "2026-10-19T23:59:00+01:00", 1, reminder_id="rem-mid"),
            _agg_event("c-2", "reminder_acknowledged", "2026-10-20T00:01:00+01:00", 2, reminder_id="rem-mid"),
            _agg_event(
                "c-3",
                "sensor_availability",
                "2026-10-19T23:30:00+01:00",
                3,
                coverage_ms=3_600_000,
                expected_ms=3_600_000,
                interval_start_at="2026-10-19T23:30:00+01:00",
                interval_end_at="2026-10-20T00:30:00+01:00",
            ),
        ],
    },
    {
        "name": "zero_coverage",
        "kind": "daily",
        "summary_date": "2026-10-19",
        "events": [
            _agg_event(
                "d-1",
                "sensor_availability",
                "2026-10-19T08:00:00+01:00",
                1,
                coverage_ms=0,
                expected_ms=1_000,
            )
        ],
    },
    {
        "name": "unavailable_coverage",
        "kind": "daily",
        "summary_date": "2026-10-19",
        "events": [
            _agg_event("e-1", "reminder_issued", "2026-10-19T08:00:00+01:00", 1, reminder_id="rem-u"),
            _agg_event("e-2", "sensor_availability", "2026-10-19T10:00:00+01:00", 2),
            _agg_event("e-3", "sensor_availability", "2026-10-19T11:00:00+01:00", 3),
        ],
    },
    {
        "name": "mixed_provenance",
        "kind": "daily",
        "summary_date": "2026-10-19",
        "events": [
            _agg_event("f-1", "reminder_issued", "2026-10-19T08:00:00+01:00", 1, reminder_id="rem-p"),
            _agg_event(
                "f-2",
                "reminder_acknowledged",
                "2026-10-19T08:01:00+01:00",
                2,
                provenance="research",
                reminder_id="rem-p",
            ),
            _agg_event(
                "f-3",
                "confirmed_rest",
                "2026-10-19T10:00:00+01:00",
                3,
                provenance="physical",
            ),
        ],
    },
    {
        "name": "partial_sync",
        "kind": "daily",
        "summary_date": "2026-10-19",
        "events": [
            _agg_event(
                "g-1",
                "reminder_issued",
                "2026-10-19T08:00:00+01:00",
                1,
                sync_status="pending",
                reminder_id="rem-s",
            ),
            _agg_event("g-2", "sensor_availability", "2026-10-19T09:00:00+01:00", 2, sync_status="synced"),
        ],
    },
    {
        "name": "empty_day",
        "kind": "daily",
        "summary_date": "2026-10-19",
        "events": [],
    },
    {
        "name": "weekly_calendar",
        "kind": "weekly",
        "start_date": "2026-10-19",
        "num_days": 7,
        "period_kind": "calendar_week",
        "events": [
            _agg_event("h-1", "reminder_issued", "2026-10-19T08:00:00+01:00", 1, reminder_id="rem-w1"),
            _agg_event("h-2", "reminder_acknowledged", "2026-10-19T08:01:00+01:00", 2, reminder_id="rem-w1"),
            _agg_event(
                "h-3",
                "sensor_availability",
                "2026-10-19T23:59:00+01:00",
                3,
                coverage_ms=86_400_000,
                expected_ms=86_400_000,
                interval_start_at="2026-10-19T00:00:00+01:00",
                interval_end_at="2026-10-20T00:00:00+01:00",
            ),
            _agg_event("h-4", "reminder_issued", "2026-10-21T08:00:00+01:00", 4, reminder_id="rem-w2"),
        ],
    },
    {
        "name": "rolling_window",
        "kind": "weekly",
        "start_date": "2026-10-19",
        "num_days": 3,
        "period_kind": "rolling_days",
        "events": [
            _agg_event("i-1", "reminder_issued", "2026-10-20T08:00:00+01:00", 1, reminder_id="rem-r"),
        ],
    },
]


INVALID_CASES: list[dict[str, Any]] = [
    {
        "name": "naive_timestamp",
        "schema": "device-event",
        "validator": "schema",
        "event": event("bad-1", "reminder_issued", "2026-10-19T08:00:00", 1, {"reminder_id": "rem-1"}),
    },
    {
        "name": "unsupported_version",
        "schema": "device-event",
        "validator": "schema",
        "event": event("bad-2", "reminder_issued", "2026-10-19T08:00:00+01:00", 1, {"reminder_id": "rem-1"}, event_schema_version="2.0.0"),
    },
    {
        "name": "unknown_event_type",
        "schema": "device-event",
        "validator": "schema",
        "event": event("bad-3", "heart_rate", "2026-10-19T08:00:00+01:00", 1, {"bpm": 70}),
    },
    {
        "name": "wrong_units",
        "schema": "device-event",
        "validator": "schema",
        "event": event(
            "bad-4",
            "sensor_availability",
            "2026-10-19T08:00:00+01:00",
            1,
            {"sensor_status": "ok", "signal_quality": "good", "sample_rate_hz": 50, "sample_rate_unit": "s"},
        ),
    },
    {
        "name": "negative_numeric",
        "schema": "device-event",
        "validator": "schema",
        "event": event("bad-5", "reminder_issued", "2026-10-19T08:00:00+01:00", -1, {"reminder_id": "rem-1"}),
    },
    {
        "name": "overflow_numeric",
        "schema": "device-event",
        "validator": "schema",
        "event": event("bad-6", "reminder_issued", "2026-10-19T08:00:00+01:00", 9_007_199_254_740_992, {"reminder_id": "rem-1"}),
    },
    {
        "name": "forged_server_fields",
        "schema": "device-event",
        "validator": "schema",
        "event": {**event("bad-7", "reminder_issued", "2026-10-19T08:00:00+01:00", 1, {"reminder_id": "rem-1"}), "server": {"wearer_ref": "attacker"}},
    },
    {
        "name": "unknown_field",
        "schema": "device-event",
        "validator": "schema",
        "event": {**event("bad-8", "reminder_issued", "2026-10-19T08:00:00+01:00", 1, {"reminder_id": "rem-1"}), "consent": True},
    },
    {
        "name": "missing_reminder_id",
        "schema": "device-event",
        "validator": "schema",
        "event": event("bad-9", "reminder_issued", "2026-10-19T08:00:00+01:00", 1, {}),
    },
    {
        "name": "physical_activity_estimate",
        "schema": "device-event",
        "validator": "schema",
        "event": event(
            "bad-10",
            "activity_estimate",
            "2026-10-19T08:00:06+01:00",
            1,
            {
                "label": "walking",
                "model_version": "tinyml-mlp/1.0.0",
                "window_start_at": "2026-10-19T08:00:00+01:00",
                "window_end_at": "2026-10-19T08:00:06+01:00",
            },
            provenance_claimed="physical",
        ),
    },
    {
        "name": "coverage_over_expected",
        "schema": "device-event",
        "validator": "semantic",
        "event": event(
            "bad-11",
            "sensor_availability",
            "2026-10-19T08:00:00+01:00",
            1,
            {"sensor_status": "ok", "signal_quality": "good", "covered_ms": 2000, "expected_ms": 1000},
        ),
    },
    {
        "name": "reversed_interval",
        "schema": "device-event",
        "validator": "semantic",
        "event": event(
            "bad-12",
            "sensor_availability",
            "2026-10-19T08:00:00+01:00",
            1,
            {
                "sensor_status": "ok",
                "signal_quality": "good",
                "interval_start_at": "2026-10-19T09:00:00+01:00",
                "interval_end_at": "2026-10-19T08:00:00+01:00",
            },
        ),
    },
    {
        "name": "empty_activity_window",
        "schema": "device-event",
        "validator": "semantic",
        "event": event(
            "bad-13",
            "activity_estimate",
            "2026-10-19T08:00:06+01:00",
            1,
            {
                "label": "walking",
                "model_version": "tinyml-mlp/1.0.0",
                "window_start_at": "2026-10-19T08:00:06+01:00",
                "window_end_at": "2026-10-19T08:00:06+01:00",
            },
        ),
    },
    {
        "name": "bad_summary_date",
        "schema": "daily-summary",
        "validator": "schema",
        "summary": {
            **{
                "summary_schema_version": "1.1.0",
                "summary_date": "2026-13-40",
                "timezone": "Africa/Tunis",
                "wearer_ref": WEARER,
                "interval_semantics": "half_open_local_day",
                "reminder_count": 0,
                "acknowledged_count": 0,
                "distinct_acknowledged_reminders": 0,
                "snoozed_count": 0,
                "distinct_snoozed_reminders": 0,
                "dismissed_count": 0,
                "confirmed_rest_count": 0,
                "coverage": {"covered_ms": 0, "expected_ms": 0, "method": "none"},
                "valid_sensor_coverage": None,
                "data_completeness": "insufficient_data",
                "sync_status": "unknown",
                "provenance_summary": [],
                "duplicate_ignored_count": 0,
                "quarantined_conflict_count": 0,
                "processor": {
                    "name": "website-typescript",
                    "version": "1.1.0",
                    "algorithm_version": "wellness-aggregation/1.1.0",
                },
            }
        },
    },
]

DIGEST_EVENTS = {
    "reminder": VALID_EVENTS["reminder_issued"],
    "confirmed_rest": VALID_EVENTS["confirmed_rest"],
    "sensor_interval": VALID_EVENTS["sensor_availability"],
    "device_sync": VALID_EVENTS["device_sync"],
    "unicode_extension": {
        **VALID_EVENTS["reminder_dismissed"],
        "event_id": "evt-dg-005",
        "extensions": {"note": "café ☕", "nested": {"a": 1, "b": [True, None, 3]}},
    },
}


def _dedup_case() -> dict[str, Any]:
    first = event("evt-dup", "reminder_issued", "2026-10-19T08:00:00+01:00", 1, {"reminder_id": "rem-1"})
    identical = json.loads(json.dumps(first))
    conflicting = json.loads(json.dumps(first))
    conflicting["device_seq"] = 2
    unique = event("evt-unique", "reminder_issued", "2026-10-19T08:05:00+01:00", 3, {"reminder_id": "rem-2"})
    return {
        "name": "duplicate_and_conflict",
        "events": [first, identical, conflicting, unique],
        "expected": {
            "accepted_event_ids": ["evt-unique"],
            "duplicate_ids": ["evt-dup"],
            "quarantined_conflicts": [
                {"event_id": "evt-dup", "reason": "conflicting_payload_for_same_event_id"}
            ],
        },
    }


def build_aggregation_expected() -> None:
    sys.path.insert(0, str(Path("../ai-backend/src").resolve()))
    from nasj_ai.wellness.canonical.aggregation import (  # noqa: PLC0415
        AggregatableEvent,
        aggregate_canonical_daily,
        aggregate_canonical_weekly,
    )

    def to_event(spec: dict[str, Any]) -> AggregatableEvent:
        return AggregatableEvent(
            event_id=spec["event_id"],
            event_type=spec["event_type"],
            wearer_ref=spec["wearer_ref"],
            occurred_at=datetime.fromisoformat(spec["occurred_at"]),
            device_seq=spec["device_seq"],
            provenance=spec["provenance"],
            validation_state=spec["validation_state"],
            sync_status=spec["sync_status"],
            reminder_id=spec["reminder_id"],
            coverage_ms=spec["coverage_ms"],
            expected_ms=spec["expected_ms"],
            interval_start_at=(
                datetime.fromisoformat(spec["interval_start_at"])
                if spec["interval_start_at"]
                else None
            ),
            interval_end_at=(
                datetime.fromisoformat(spec["interval_end_at"])
                if spec["interval_end_at"]
                else None
            ),
        )

    for case in AGGREGATION_CASES:
        events = [to_event(spec) for spec in case["events"]]
        if case["kind"] == "daily":
            case["expected"] = aggregate_canonical_daily(
                events=events,
                wearer_ref=WEARER,
                summary_date=case["summary_date"],
            )
        elif case["kind"] == "daily-multi":
            case["expected"] = [
                aggregate_canonical_daily(
                    events=events,
                    wearer_ref=WEARER,
                    summary_date=day,
                )
                for day in case["dates"]
            ]
        else:
            case["expected"] = aggregate_canonical_weekly(
                events=events,
                wearer_ref=WEARER,
                start_date=case["start_date"],
                num_days=case["num_days"],
                period_kind=case["period_kind"],
            )


def compute_digests() -> dict[str, str]:
    import hashlib

    def canonical(value: Any) -> Any:
        if value is None or isinstance(value, (bool, str, int)):
            return value
        if isinstance(value, float):
            raise ValueError("digest fixtures must not contain floats")
        if isinstance(value, dict):
            return {key: canonical(value[key]) for key in sorted(value)}
        if isinstance(value, list):
            return [canonical(item) for item in value]
        raise ValueError(f"unsupported {type(value)}")

    result: dict[str, str] = {}
    for name, value in DIGEST_EVENTS.items():
        scope = {key: member for key, member in value.items() if key != "received_at"}
        encoded = json.dumps(canonical(scope), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        result[name] = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return result


def write_json(relative: str, value: Any) -> None:
    path = FIXTURES / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    build_aggregation_expected()
    digests = compute_digests()
    write_json("valid/device-events.json", VALID_EVENTS)
    write_json("valid/accepted-events.json", ACCEPTED_EVENTS)
    write_json("valid/processing-results.json", PROCESSING_RESULTS)
    write_json("valid/device-status.json", DEVICE_STATUS)
    write_json("valid/settings.json", SETTINGS)
    write_json("aggregation/cases.json", {"contract_release": "1.1.0", "cases": AGGREGATION_CASES})
    write_json("invalid/cases.json", {"contract_release": "1.1.0", "cases": INVALID_CASES})
    write_json(
        "digests/events.json",
        {
            "contract_release": "1.1.0",
            "algorithm": "jcs-sha256",
            "events": DIGEST_EVENTS,
            "digests": digests,
        },
    )
    write_json("dedup/cases.json", {"contract_release": "1.1.0", "cases": [_dedup_case()]})
    print(f"wrote fixtures under {FIXTURES}")


if __name__ == "__main__":
    main()
