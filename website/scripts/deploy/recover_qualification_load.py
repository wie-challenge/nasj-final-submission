#!/usr/bin/env python3
"""Reconstruct a partial workload ledger after interruption; never call it success."""
import argparse
import json
from pathlib import Path


def recover(path: Path) -> dict:
    offers = {}
    truncated = False
    saw_untracked_record = False
    with path.open("rb") as source:
        for raw in source:
            try:
                row = json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                truncated = True
                break
            event = row.get("event")
            if event not in {"offered", "accepted", "dropped", "completed", "cancelled"}:
                saw_untracked_record = True
                continue
            kind = row.get("kind") or ("assistant" if row.get("op", "").endswith("/assistant/chat") else "user")
            key = (kind, row.get("offer_sequence"))
            if event == "offered":
                if key in offers:
                    raise ValueError("duplicate offered event")
                offers[key] = {"disposition": "undetermined", "outcome": None}
            elif key not in offers:
                raise ValueError("event lacks preceding offer")
            elif event in ("accepted", "dropped"):
                if offers[key]["disposition"] != "undetermined":
                    raise ValueError("duplicate offer disposition")
                offers[key]["disposition"] = event
            else:
                if offers[key]["disposition"] != "accepted" or offers[key]["outcome"] is not None:
                    raise ValueError("invalid terminal request event")
                offers[key]["outcome"] = event
    if saw_untracked_record:
        raise ValueError("partial file contains records outside the recoverable offer ledger")
    counts = {"offered": len(offers), "dropped": 0, "completed": 0, "cancelled": 0, "interrupted_inflight": 0, "undetermined_disposition": 0}
    for value in offers.values():
        if value["disposition"] == "dropped":
            counts["dropped"] += 1
        elif value["disposition"] == "undetermined":
            counts["undetermined_disposition"] += 1
        elif value["outcome"]:
            counts[value["outcome"]] += 1
        else:
            counts["interrupted_inflight"] += 1
    return {"state": "incomplete", "reason": "recovered_partial_ledger", "truncated_final_record": truncated, **counts}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("partial", type=Path)
    args = parser.parse_args()
    print(json.dumps(recover(args.partial), sort_keys=True))


if __name__ == "__main__":
    main()
