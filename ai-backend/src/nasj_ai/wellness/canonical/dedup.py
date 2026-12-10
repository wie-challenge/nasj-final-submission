"""Deterministic canonical deduplication over raw device-event wire objects."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from nasj_ai.wellness.canonical.digest import digest_device_event
from nasj_ai.wellness.canonical.models import parse_device_event


def deduplicate_canonical_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Deduplicate identical ids and quarantine *all* copies of a conflicting id.

    The function is order-independent for survivors: accepted events are sorted by
    ``(occurred_at, device_seq, event_id)``. Arrival order only decides which copy of an
    identical duplicate is reported first.
    """
    seen: dict[tuple[str, str, str], tuple[dict[str, Any], str]] = {}
    conflicted: set[tuple[str, str, str]] = set()
    duplicate_ids: list[str] = []
    quarantined_conflicts: list[dict[str, str]] = []

    for event in events:
        parse_device_event(event)
        event_id = str(event["event_id"])
        device = event["device"]
        identity = (str(device["device_id"]), str(event["boot_id"]), event_id)
        digest = digest_device_event(event)
        if identity in conflicted:
            quarantined_conflicts.append(
                {"event_id": event_id, "reason": "conflicting_payload_already_quarantined"}
            )
            continue
        previous = seen.get(identity)
        if previous is not None:
            if previous[1] == digest:
                duplicate_ids.append(event_id)
            else:
                conflicted.add(identity)
                seen.pop(identity, None)
                quarantined_conflicts.append(
                    {"event_id": event_id, "reason": "conflicting_payload_for_same_event_id"}
                )
        else:
            seen[identity] = (event, digest)

    accepted = sorted(
        (pair[0] for pair in seen.values()),
        key=lambda event: (
            datetime.fromisoformat(str(event["occurred_at"]).replace("Z", "+00:00")),
            int(event["device_seq"]),
            str(event["event_id"]),
        ),
    )
    scopes: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for event in accepted:
        device_id = str(event["device"]["device_id"])
        boot_id = str(event["boot_id"])
        scopes.setdefault((device_id, boot_id), []).append(event)
    sequence_gaps: list[dict[str, Any]] = []
    for (device_id, boot_id), scoped_events in sorted(scopes.items()):
        ordered = sorted(
            scoped_events, key=lambda event: (int(event["device_seq"]), str(event["event_id"]))
        )
        for previous_event, following_event in zip(ordered, ordered[1:], strict=False):
            previous_sequence = int(previous_event["device_seq"])
            next_sequence = int(following_event["device_seq"])
            if next_sequence > previous_sequence + 1:
                sequence_gaps.append(
                    {
                        "device_id": device_id,
                        "boot_id": boot_id,
                        "after_sequence": previous_sequence,
                        "next_sequence": next_sequence,
                    }
                )
    return {
        "accepted_events": accepted,
        "duplicate_ids": duplicate_ids,
        "quarantined_conflicts": quarantined_conflicts,
        "sequence_gaps": sequence_gaps,
    }
