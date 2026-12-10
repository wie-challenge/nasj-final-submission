"""Read-only runtime status for the packaged, research-only Kumo checkpoint."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import TypedDict

KUMO_CHECKPOINT_SHA256 = "e7c2c06ac290d5ad42c8528caaefea3e6e0cb3d77227d2eca79f81ee427811a5"
KUMO_REVISION = "5724bc9d0459c1cc8b114a67288925298ed380c8"


class KumoRuntimeStatus(TypedDict):
    model_available: bool
    model_verified: bool
    model_revision: str
    qualification_status: str
    inference_enabled: bool


def get_kumo_runtime_status(checkpoint_path: Path) -> KumoRuntimeStatus:
    """Confirm the pinned asset is present while keeping inference disabled."""
    available = checkpoint_path.is_file() and not checkpoint_path.is_symlink()
    verified = False
    if available:
        digest = hashlib.sha256()
        with checkpoint_path.open("rb") as checkpoint:
            for block in iter(lambda: checkpoint.read(1024 * 1024), b""):
                digest.update(block)
        verified = digest.hexdigest() == KUMO_CHECKPOINT_SHA256
    return {
        "model_available": available,
        "model_verified": verified,
        "model_revision": KUMO_REVISION,
        "qualification_status": "research_only_not_qualified",
        "inference_enabled": False,
    }
