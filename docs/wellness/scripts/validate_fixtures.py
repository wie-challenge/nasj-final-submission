#!/usr/bin/env python3
"""Validate every shared wellness fixture with the dependency-free reference validator.

Checks performed:

* every ``valid/*`` fixture matches its declared schema;
* every ``invalid/*`` case is rejected by the schema or by a semantic rule;
* every aggregation expected output matches the daily/weekly schema, and (when the
  AI-backend canonical package is importable) is reproduced bit-for-bit by the Python
  reference implementation;
* every digest fixture reproduces its ``jcs-sha256`` value;
* every dedup case reproduces its accepted/duplicate/quarantined split.

Run from the repository root::

    PYTHONPATH=ai-backend/src python3 contracts/wellness/scripts/validate_fixtures.py
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import jcs  # noqa: E402
from json_schema_lite import SchemaStore, validate  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
V1 = ROOT / "v1"
FIXTURES = V1 / "fixtures"
STORE = SchemaStore(V1)
WEARER = "wearer-001"


def load(relative: str) -> Any:
    return json.loads((FIXTURES / relative).read_text(encoding="utf-8"))


def _semantic_errors(event: dict[str, Any]) -> list[str]:
    payload = event.get("event_payload") or {}
    event_type = event.get("event_type")
    errors: list[str] = []
    if event_type == "sensor_availability":
        covered = payload.get("covered_ms")
        expected = payload.get("expected_ms")
        if covered is not None and expected is not None and covered > expected:
            errors.append("covered_ms exceeds expected_ms")
        start = payload.get("interval_start_at")
        end = payload.get("interval_end_at")
        if (start is None) != (end is None):
            errors.append("sensor interval requires both bounds")
        if start is not None and end is not None:
            if _parse(end) <= _parse(start):
                errors.append("sensor interval must be non-empty")
        if payload.get("sample_rate_hz") is not None and payload.get("sample_rate_unit") != "hz":
            errors.append("sample_rate_unit must be hz")
    if event_type == "activity_estimate":
        start = payload.get("window_start_at")
        end = payload.get("window_end_at")
        if start is not None and end is not None and _parse(end) <= _parse(start):
            errors.append("activity window must be non-empty")
    if event_type == "confirmed_rest":
        start = payload.get("rest_start_at")
        end = payload.get("rest_end_at")
        if payload.get("duration_ms") is None and (start is None or end is None):
            errors.append("confirmed_rest requires a duration or bounds")
        if start is not None and end is not None and _parse(end) <= _parse(start):
            errors.append("confirmed_rest bounds must be non-empty")
    return errors


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def check_valid(errors: list[str]) -> None:
    for entry in json.loads((FIXTURES / "index.json").read_text(encoding="utf-8"))["fixtures"]:
        if entry["kind"] not in {"map", "array", "object"}:
            continue
        schema = entry["schema"]
        payload = load(entry["path"])
        if entry["kind"] == "map":
            for name, value in payload.items():
                for problem in validate(value, schema, STORE):
                    errors.append(f"{entry['path']}[{name}]: {problem}")
        elif entry["kind"] == "array":
            for index, value in enumerate(payload):
                for problem in validate(value, schema, STORE):
                    errors.append(f"{entry['path']}[{index}]: {problem}")
        else:
            for problem in validate(payload, schema, STORE):
                errors.append(f"{entry['path']}: {problem}")


def check_invalid(errors: list[str]) -> None:
    for case in load("invalid/cases.json")["cases"]:
        target = case.get("event", case.get("accepted_event", case.get("summary")))
        schema = f"{case['schema']}.schema.json"
        problems = validate(target, schema, STORE)
        if case["validator"] == "schema":
            if not problems:
                errors.append(f"invalid/{case['name']}: schema accepted an invalid document")
        else:
            if not _semantic_errors(target):
                errors.append(f"invalid/{case['name']}: semantic rule did not reject the document")


def check_aggregation_schema(errors: list[str]) -> None:
    for case in load("aggregation/cases.json")["cases"]:
        expected = case["expected"]
        if case["kind"] == "weekly":
            targets = [("weekly-summary.schema.json", expected, case["name"])]
        elif case["kind"] == "daily-multi":
            targets = [
                ("daily-summary.schema.json", value, f"{case['name']}[{index}]")
                for index, value in enumerate(expected)
            ]
        else:
            targets = [("daily-summary.schema.json", expected, case["name"])]
        for schema, value, label in targets:
            for problem in validate(value, schema, STORE):
                errors.append(f"aggregation/{label}: {problem}")


def _normalize(value: Any) -> Any:
    if isinstance(value, dict):
        result = {}
        for key, member in value.items():
            if key == "processor" and isinstance(member, dict):
                result[key] = {"algorithm_version": member.get("algorithm_version")}
            else:
                result[key] = _normalize(member)
        return result
    if isinstance(value, list):
        return [_normalize(item) for item in value]
    return value


def check_aggregation_parity(errors: list[str]) -> bool:
    try:
        from nasj_ai.wellness.canonical.aggregation import (  # noqa: PLC0415
            AggregatableEvent,
            aggregate_canonical_daily,
            aggregate_canonical_weekly,
        )
    except ModuleNotFoundError:
        return False

    def to_event(spec: dict[str, Any]) -> AggregatableEvent:
        return AggregatableEvent(
            event_id=spec["event_id"],
            event_type=spec["event_type"],
            wearer_ref=spec["wearer_ref"],
            occurred_at=_parse(spec["occurred_at"]),
            device_seq=spec["device_seq"],
            provenance=spec["provenance"],
            validation_state=spec["validation_state"],
            sync_status=spec["sync_status"],
            reminder_id=spec["reminder_id"],
            coverage_ms=spec["coverage_ms"],
            expected_ms=spec["expected_ms"],
            interval_start_at=(
                _parse(spec["interval_start_at"]) if spec["interval_start_at"] else None
            ),
            interval_end_at=(
                _parse(spec["interval_end_at"]) if spec["interval_end_at"] else None
            ),
        )

    for case in load("aggregation/cases.json")["cases"]:
        events = [to_event(spec) for spec in case["events"]]
        if case["kind"] == "daily":
            actual = aggregate_canonical_daily(
                events=events, wearer_ref=WEARER, summary_date=case["summary_date"]
            )
        elif case["kind"] == "daily-multi":
            actual = [
                aggregate_canonical_daily(
                    events=events, wearer_ref=WEARER, summary_date=day
                )
                for day in case["dates"]
            ]
        else:
            actual = aggregate_canonical_weekly(
                events=events,
                wearer_ref=WEARER,
                start_date=case["start_date"],
                num_days=case["num_days"],
                period_kind=case["period_kind"],
            )
        if json.dumps(_normalize(actual), sort_keys=True) != json.dumps(
            _normalize(case["expected"]), sort_keys=True
        ):
            errors.append(f"aggregation/{case['name']}: Python reference output drifted")
    return True


def check_digests(errors: list[str]) -> None:
    fixture = load("digests/events.json")
    for name, event in fixture["events"].items():
        actual = jcs.digest_device_event(event)
        if actual != fixture["digests"][name]:
            errors.append(f"digests/{name}: expected {fixture['digests'][name]}, got {actual}")


def check_dedup(errors: list[str]) -> None:
    for case in load("dedup/cases.json")["cases"]:
        seen: dict[tuple[str, str, str], tuple[dict[str, Any], str]] = {}
        conflicted: set[tuple[str, str, str]] = set()
        duplicates: list[str] = []
        for event in case["events"]:
            event_id = event["event_id"]
            identity = (event["device"]["device_id"], event["boot_id"], event_id)
            digest = jcs.digest_device_event(event)
            if identity in conflicted:
                continue
            if identity in seen:
                if seen[identity][1] == digest:
                    duplicates.append(event_id)
                else:
                    conflicted.add(identity)
                    seen.pop(identity)
            else:
                seen[identity] = (event, digest)
        expected = case["expected"]
        accepted = [entry[0] for entry in seen.values()]
        if sorted(event["event_id"] for event in accepted) != sorted(expected["accepted_event_ids"]):
            errors.append(f"dedup/{case['name']}: accepted ids drifted")
        if duplicates != expected["duplicate_ids"]:
            errors.append(f"dedup/{case['name']}: duplicate ids drifted")
        if len(conflicted) != len(expected["quarantined_conflicts"]):
            errors.append(f"dedup/{case['name']}: quarantine count drifted")
        scopes: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for event in accepted:
            scope = (event["device"]["device_id"], event["boot_id"])
            scopes.setdefault(scope, []).append(event)
        sequence_gaps = []
        for (device_id, boot_id), scoped_events in sorted(scopes.items()):
            ordered = sorted(scoped_events, key=lambda event: (event["device_seq"], event["event_id"]))
            for previous, following in zip(ordered, ordered[1:], strict=False):
                if following["device_seq"] > previous["device_seq"] + 1:
                    sequence_gaps.append({
                        "device_id": device_id,
                        "boot_id": boot_id,
                        "after_sequence": previous["device_seq"],
                        "next_sequence": following["device_seq"],
                    })
        if sequence_gaps != expected["sequence_gaps"]:
            errors.append(f"dedup/{case['name']}: sequence gap drift")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-aggregation-parity",
        action="store_true",
        help="validate shape only; do not import the AI-backend canonical package",
    )
    args = parser.parse_args(argv)

    errors: list[str] = []
    check_valid(errors)
    check_invalid(errors)
    check_aggregation_schema(errors)
    check_digests(errors)
    check_dedup(errors)
    parity = False if args.skip_aggregation_parity else check_aggregation_parity(errors)

    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        print(f"fixture-validation-failed ({len(errors)} problems)", file=sys.stderr)
        return 1

    parity_note = "with aggregation parity" if parity else "shape only (aggregation parity skipped)"
    print(f"fixtures-valid ({parity_note})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
