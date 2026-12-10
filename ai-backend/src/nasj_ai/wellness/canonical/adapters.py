"""Adapters from legacy and server shapes into canonical aggregation input."""

from __future__ import annotations

from typing import Any

from nasj_ai.wellness.canonical.aggregation import AggregatableEvent
from nasj_ai.wellness.canonical.models import AcceptedEvent, EventSyncStatus

DATASET_TO_WIRE_PROVENANCE = {
    "synthetic": "simulated",
    "public_research": "research",
    "nasj_consented": "research",
}


def accepted_to_aggregatable(accepted: AcceptedEvent) -> AggregatableEvent:
    """Map a server-accepted event to the canonical aggregation input."""
    event = accepted.event
    payload = event.payload_model()
    data = payload.model_dump()
    sync_status: EventSyncStatus | None = event.sync_status
    if event.event_type == "device_sync":
        sync_status = data["sync_status"]
    return AggregatableEvent(
        event_id=event.event_id,
        event_type=event.event_type,
        wearer_ref=accepted.server.wearer_ref,
        occurred_at=event.occurred_at,
        device_seq=event.device_seq,
        provenance=accepted.server.provenance_assigned,
        validation_state=accepted.server.validation_state,
        sync_status=sync_status,
        reminder_id=data.get("reminder_id"),
        coverage_ms=data.get("covered_ms"),
        expected_ms=data.get("expected_ms"),
        interval_start_at=data.get("interval_start_at"),
        interval_end_at=data.get("interval_end_at"),
    )


def legacy_event_to_aggregatable(event: Any) -> AggregatableEvent:
    """Map the legacy AI-backend ``WellnessEvent`` (1.0.0) into canonical input."""
    return AggregatableEvent(
        event_id=event.event_id,
        event_type=event.event_type,
        wearer_ref=event.wearer_ref,
        occurred_at=event.occurred_at,
        device_seq=event.device_seq,
        provenance=event.provenance,
        validation_state=event.validation_state,
        sync_status=event.sync_status,
        reminder_id=event.reminder_id,
        coverage_ms=event.coverage_ms,
        expected_ms=event.expected_ms,
        interval_start_at=None,
        interval_end_at=None,
    )


def dataset_provenance_to_wire(provenance: str) -> str:
    """Map dataset provenance vocabulary onto the three canonical wire values."""
    return DATASET_TO_WIRE_PROVENANCE.get(provenance, provenance)
