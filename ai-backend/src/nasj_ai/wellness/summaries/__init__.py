"""Pure deterministic personal wellness event contracts and summary aggregation."""

from nasj_ai.wellness.summaries.aggregation import (
    DailyWellnessSummary,
    WeeklyWellnessSummary,
    aggregate_daily_summary,
    aggregate_weekly_summary,
)
from nasj_ai.wellness.summaries.events import (
    DeduplicationResult,
    WellnessEvent,
    deduplicate_events,
)
from nasj_ai.wellness.summaries.privacy import (
    WellnessAccessContext,
    authorize_wearer_summary_access,
)

__all__ = [
    "DailyWellnessSummary",
    "DeduplicationResult",
    "WeeklyWellnessSummary",
    "WellnessAccessContext",
    "WellnessEvent",
    "aggregate_daily_summary",
    "aggregate_weekly_summary",
    "authorize_wearer_summary_access",
    "deduplicate_events",
]
