import type {
  AggregatableEvent,
  CanonicalDailySummary,
  CanonicalEventType,
  CanonicalProvenance,
  CanonicalSummarySyncStatus,
  CanonicalWeeklySummary,
} from './types.js';
import type {
  DailyWellnessSummary,
  WellnessEvent,
  WellnessProvenance,
  WellnessSyncStatus,
  WeeklyWellnessSummary,
} from '../wellness.js';

/** Map a frozen W0 camelCase event into the canonical aggregation input. */
export function legacyEventToAggregatable(event: WellnessEvent): AggregatableEvent {
  return {
    eventId: event.eventId,
    eventType: event.eventType as CanonicalEventType,
    wearerRef: event.wearerRef,
    occurredAt: event.occurredAt,
    deviceSeq: event.deviceSeq,
    provenance: event.provenance as CanonicalProvenance,
    validationState: event.validationState,
    syncStatus: (event.syncStatus ?? null) as AggregatableEvent['syncStatus'],
    reminderId: event.reminderId ?? null,
    coverageMs: event.coverageMs ?? null,
    expectedMs: event.expectedMs ?? null,
    intervalStartAt: event.intervalStartAt ?? null,
    intervalEndAt: event.intervalEndAt ?? null,
  };
}

export function canonicalDailyToLegacy(summary: CanonicalDailySummary): DailyWellnessSummary {
  return {
    summarySchemaVersion: '1.0.0',
    summaryDate: summary.summaryDate,
    timezone: summary.timezone,
    wearerRef: summary.wearerRef,
    reminderCount: summary.reminderCount,
    acknowledgedCount: summary.acknowledgedCount,
    distinctAcknowledgedReminders: summary.distinctAcknowledgedReminders,
    snoozedCount: summary.snoozedCount,
    distinctSnoozedReminders: summary.distinctSnoozedReminders,
    dismissedCount: summary.dismissedCount,
    confirmedRestCount: summary.confirmedRestCount,
    validSensorCoverage: summary.validSensorCoverage,
    dataCompleteness: summary.dataCompleteness,
    syncStatus: summary.syncStatus as WellnessSyncStatus,
    provenanceSummary: summary.provenanceSummary as WellnessProvenance[],
    duplicateIgnoredCount: summary.duplicateIgnoredCount,
    quarantinedConflictCount: summary.quarantinedConflictCount,
  };
}

export function canonicalWeeklyToLegacy(summary: CanonicalWeeklySummary): WeeklyWellnessSummary {
  return {
    summarySchemaVersion: '1.0.0',
    startDate: summary.period.startDate,
    endDate: summary.period.endDate,
    timezone: summary.timezone,
    wearerRef: summary.wearerRef,
    totalReminders: summary.totalReminders,
    totalAcknowledged: summary.totalAcknowledged,
    totalSnoozed: summary.totalSnoozed,
    totalDismissed: summary.totalDismissed,
    totalConfirmedRest: summary.totalConfirmedRest,
    dailyDistribution: summary.dailyDistribution,
    validSensorCoverage: summary.validSensorCoverage,
    daysWithData: summary.daysWithData,
    missingDays: summary.missingDays,
    isPartialWeek: summary.isPartialWeek,
    dailySummaries: summary.dailySummaries.map(canonicalDailyToLegacy),
  };
}

/** Legacy default-timezone helper retained for source compatibility. */
export type LegacySyncStatus = WellnessSyncStatus;
export type LegacySummarySyncStatus = CanonicalSummarySyncStatus;
