"""Strict personal wellness event contract and offline deduplication."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Self

from pydantic import Field, model_validator

from nasj_ai.schemas.common import Identifier, StrictModel

EVENT_SCHEMA_VERSION: Literal["1.0.0"] = "1.0.0"

WellnessEventType = Literal[
    "reminder_issued",
    "reminder_acknowledged",
    "reminder_snoozed",
    "reminder_dismissed",
    "confirmed_rest",
    "sensor_availability",
    "activity_estimate",
    "device_sync",
]

EventProvenance = Literal["physical", "simulated", "research"]
ValidationState = Literal["valid", "invalid", "unverified"]
SyncState = Literal["synced", "pending", "partial", "offline"]
ActivityEstimateLabel = Literal[
    "walking", "manual_work_proxy", "stationary_proxy", "other", "unknown"
]


class WellnessEvent(StrictModel):
    """Versioned personal wellness event with strict provenance and validation."""

    event_id: Identifier
    schema_version: Literal["1.0.0"] = EVENT_SCHEMA_VERSION
    wearer_ref: Identifier
    occurred_at: datetime
    received_at: datetime | None = None
    device_seq: int = Field(ge=0)
    event_type: WellnessEventType
    reminder_id: Identifier | None = None
    provenance: EventProvenance
    validation_state: ValidationState = "valid"
    model_version: str | None = Field(default=None, max_length=64)
    coverage_ms: int | None = Field(default=None, ge=0)
    expected_ms: int | None = Field(default=None, ge=0)
    missing_intervals: int | None = Field(default=None, ge=0)
    sync_status: SyncState | None = None
    activity_estimate_label: ActivityEstimateLabel | None = None

    @model_validator(mode="after")
    def validate_event_semantics(self) -> Self:
        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("occurred_at must be timezone-aware")
        if self.received_at is not None and (
            self.received_at.tzinfo is None or self.received_at.utcoffset() is None
        ):
            raise ValueError("received_at must be timezone-aware when provided")
        if self.event_type in (
            "reminder_issued",
            "reminder_acknowledged",
            "reminder_snoozed",
            "reminder_dismissed",
        ):
            if self.reminder_id is None:
                raise ValueError(f"reminder_id is required for event_type='{self.event_type}'")
        if self.event_type == "activity_estimate":
            if self.provenance == "physical":
                raise ValueError(
                    "activity_estimate events are disabled for physical provenance until "
                    "target-domain qualification is completed"
                )
            if self.activity_estimate_label is None or self.model_version is None:
                raise ValueError(
                    "activity_estimate requires both activity_estimate_label and model_version"
                )
        if self.event_type == "sensor_availability":
            if self.coverage_ms is not None and self.expected_ms is not None:
                if self.coverage_ms > self.expected_ms:
                    raise ValueError("coverage_ms cannot exceed expected_ms")
        return self


def _canonical_event_digest(ev: WellnessEvent) -> str:
    payload = ev.model_dump(mode="json", exclude={"received_at"})
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class DeduplicationResult:
    """Result of deterministic offline event deduplication and conflict quarantine."""

    accepted_events: list[WellnessEvent]
    duplicate_ids: list[str]
    quarantined_conflicts: list[dict[str, str]]


def deduplicate_events(events: list[WellnessEvent]) -> DeduplicationResult:
    """Deduplicate identical event_ids and quarantine conflicting payloads."""
    seen: dict[str, tuple[WellnessEvent, str]] = {}
    conflicted_ids: set[str] = set()
    duplicate_ids: list[str] = []
    conflicts: list[dict[str, str]] = []

    for ev in events:
        digest = _canonical_event_digest(ev)
        if ev.event_id in conflicted_ids:
            conflicts.append(
                {"event_id": ev.event_id, "reason": "conflicting_payload_already_quarantined"}
            )
            continue
        if ev.event_id in seen:
            _, prev_digest = seen[ev.event_id]
            if digest == prev_digest:
                duplicate_ids.append(ev.event_id)
            else:
                conflicted_ids.add(ev.event_id)
                seen.pop(ev.event_id)
                conflicts.append(
                    {
                        "event_id": ev.event_id,
                        "reason": "conflicting_payload_for_same_event_id",
                    }
                )
        else:
            seen[ev.event_id] = (ev, digest)

    accepted = sorted(
        (pair[0] for pair in seen.values()),
        key=lambda e: (e.occurred_at, e.device_seq, e.event_id),
    )
    return DeduplicationResult(
        accepted_events=accepted,
        duplicate_ids=duplicate_ids,
        quarantined_conflicts=conflicts,
    )
