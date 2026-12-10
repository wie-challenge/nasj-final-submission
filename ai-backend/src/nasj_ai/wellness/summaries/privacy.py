"""Strict privacy and wearer-ownership authorization boundaries for wellness summaries."""

from __future__ import annotations

from typing import Literal

from nasj_ai.schemas.common import Identifier, StrictModel

FORBIDDEN_COMMERCIAL_ROLES: frozenset[str] = frozenset(
    {
        "buyer",
        "commercial_org",
        "association_coordinator",
        "pricing_service",
        "allocation_engine",
        "analytics_bi",
        "platform_admin",
    }
)


class WellnessAccessContext(StrictModel):
    """Caller identity and role context for personal wellness summary access."""

    actor_id: Identifier
    actor_role: Literal[
        "wearer",
        "buyer",
        "commercial_org",
        "association_coordinator",
        "pricing_service",
        "allocation_engine",
        "analytics_bi",
        "platform_admin",
    ]
    explicit_wearer_consent: bool = False


def authorize_wearer_summary_access(
    *,
    ctx: WellnessAccessContext,
    target_wearer_ref: str,
) -> None:
    """Enforce strict wearer ownership; reject commercial roles and cross-user access."""
    if ctx.actor_role in FORBIDDEN_COMMERCIAL_ROLES:
        raise PermissionError(
            f"Role '{ctx.actor_role}' is forbidden from accessing personal wellness summaries"
        )
    if ctx.actor_role != "wearer" or not ctx.explicit_wearer_consent:
        raise PermissionError("Wearer-owned access with explicit wearer consent is required")
    if ctx.actor_id != target_wearer_ref:
        raise PermissionError("Cross-user access to personal wellness summaries is forbidden")
