"""Deterministic participant-level dataset splitting and leakage checks."""

from __future__ import annotations

import numpy as np


def split_participants(
    participant_ids: list[str],
    split_counts: dict[str, int],
    *,
    seed: int,
) -> dict[str, list[str]]:
    """Deterministically assign participants to disjoint splits."""
    unique = sorted(set(participant_ids))
    if len(unique) != len(participant_ids):
        raise ValueError("participant_ids contains duplicates")

    total_requested = sum(split_counts.values())
    if total_requested != len(unique):
        raise ValueError(
            f"Split counts sum to {total_requested}, but {len(unique)} participants provided"
        )

    rng = np.random.default_rng(seed)
    shuffled = list(rng.permutation(unique))

    assignments: dict[str, list[str]] = {}
    cursor = 0
    for split_name, count in split_counts.items():
        if count < 1:
            raise ValueError(f"Split '{split_name}' must have at least 1 participant")
        assignments[split_name] = sorted(str(p) for p in shuffled[cursor : cursor + count])
        cursor += count

    verify_participant_isolation(assignments)
    return assignments


def verify_participant_isolation(split_participants_map: dict[str, list[str]]) -> None:
    """Verify no participant appears in more than one split."""
    seen: dict[str, str] = {}
    for split_name, pids in split_participants_map.items():
        for pid in pids:
            if pid in seen:
                raise ValueError(
                    f"Participant '{pid}' leaks across splits '{seen[pid]}' and '{split_name}'"
                )
            seen[pid] = split_name
