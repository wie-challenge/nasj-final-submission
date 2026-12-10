"""Coarse lifecycle gate for legacy manifest dictionaries (no MLflow dependency).

This metadata check applies lifecycle and research identity rules. Runtime activation must use
``nasj_ai.mlops.release.verify_release_for_activation``, which verifies checksums and a human
approver's signature against an operator-controlled trust store.
"""

from __future__ import annotations

from collections.abc import Mapping

# Quarantined identities from the private physiological research catalog.
RESEARCH_MODEL_NAMES = frozenset(
    {
        "nasj-kumo-physiological-v1",
        "nasj-wellness-physiological-anomaly-detector-research",
    }
)
RESEARCH_ARTIFACT_SHA256 = frozenset(
    {
        "bc34ee8b858bdd87f00e638c302c68dda09068610486c6817d2d80a009680002",
        "3a48d4936b500012996b38bfd71fcb72ab600f73811df548248a187313a435ea",
        "cc38d7294797f343a2ddbc746dd209bf41ecbd0529e2ff44310dc0ee1b3d6fd6",
    }
)


def is_research_artifact_sha256(digest: str) -> bool:
    return digest in RESEARCH_ARTIFACT_SHA256


def assert_model_approved_for_deployment(manifest: Mapping[str, object]) -> None:
    """Reject anything not explicitly marked approved. Missing fields are rejected."""
    if manifest.get("research_only") is True or any(
        name in RESEARCH_MODEL_NAMES
        for name in (manifest.get("model_name"), manifest.get("candidate"))
        if isinstance(name, str)
    ):
        raise PermissionError("Research-only model cannot be promoted.")
    approval_status = manifest.get("approval_status")
    lifecycle_status = manifest.get("lifecycle_status")
    if approval_status != "approved":
        raise PermissionError(
            f"Model cannot be promoted: approval_status={approval_status!r} (must be 'approved')."
        )
    if lifecycle_status != "approved":
        raise PermissionError(
            f"Model cannot be promoted: lifecycle_status={lifecycle_status!r} (must be 'approved')."
        )
