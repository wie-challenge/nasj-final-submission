import { createHash } from 'node:crypto';
import { aggregateCanonicalDaily, aggregateCanonicalWeekly } from './wellness/wire.js';
import {
  canonicalDailyToLegacy,
  canonicalWeeklyToLegacy,
  legacyEventToAggregatable,
} from './wellness/legacy-adapter.js';
import { z } from 'zod';

export const WELLNESS_EVENT_SCHEMA_VERSION = '1.0.0' as const;
export const WELLNESS_SUMMARY_SCHEMA_VERSION = '1.0.0' as const;
export const DEFAULT_WELLNESS_TIMEZONE = 'Africa/Tunis' as const;

export const WELLNESS_SETTINGS_LIMITS = {
  reminderIntervalMs: { min: 60_000, max: 14_400_000 },
  restResetMs: { min: 10_000, max: 3_600_000 },
  cooldownMs: { min: 30_000, max: 3_600_000 },
} as const;

const boundedMilliseconds = (limits: { min: number; max: number }) =>
  z.number().int().safe().min(limits.min).max(limits.max);

export const wellnessSettingsPatchSchema = z
  .object({
    reminderIntervalMs: boundedMilliseconds(WELLNESS_SETTINGS_LIMITS.reminderIntervalMs).optional(),
    restResetMs: boundedMilliseconds(WELLNESS_SETTINGS_LIMITS.restResetMs).optional(),
    cooldownMs: boundedMilliseconds(WELLNESS_SETTINGS_LIMITS.cooldownMs).optional(),
    collectionEnabled: z.boolean().optional(),
    syncEnabled: z.boolean().optional(),
    researchOptIn: z.boolean().optional(),
  })
  .strict();

export type WellnessSettingsPatch = z.infer<typeof wellnessSettingsPatchSchema>;

export type WellnessEventType =
  | 'reminder_issued'
  | 'reminder_acknowledged'
  | 'reminder_snoozed'
  | 'reminder_dismissed'
  | 'confirmed_rest'
  | 'sensor_availability'
  | 'activity_estimate'
  | 'device_sync';

export type WellnessProvenance = 'physical' | 'simulated' | 'research';
export type WellnessValidationState = 'valid' | 'invalid' | 'unverified';
export type WellnessSyncStatus = 'synced' | 'pending' | 'partial' | 'offline' | 'unknown';
export type WellnessDataCompleteness =
  | 'complete'
  | 'partial'
  | 'insufficient_data'
  | 'no_reminders';

export interface WellnessEvent {
  eventId: string;
  schemaVersion: '1.0.0';
  wearerRef: string;
  occurredAt: string; // ISO-8601 with explicit offset or Z
  receivedAt?: string | null;
  deviceSeq: number;
  eventType: WellnessEventType;
  reminderId?: string | null;
  provenance: WellnessProvenance;
  validationState: WellnessValidationState;
  modelVersion?: string | null;
  coverageMs?: number | null;
  expectedMs?: number | null;
  missingIntervals?: number | null;
  syncStatus?: Exclude<WellnessSyncStatus, 'unknown'> | null;
  activityEstimateLabel?:
    | 'walking'
    | 'manual_work_proxy'
    | 'stationary_proxy'
    | 'other'
    | 'unknown'
    | null;
  intervalStartAt?: string | null;
  intervalEndAt?: string | null;
}

export interface DailyWellnessSummary {
  summarySchemaVersion: '1.0.0';
  summaryDate: string; // YYYY-MM-DD
  timezone: string;
  wearerRef: string;
  reminderCount: number;
  acknowledgedCount: number;
  distinctAcknowledgedReminders: number;
  snoozedCount: number;
  distinctSnoozedReminders: number;
  dismissedCount: number;
  confirmedRestCount: number;
  validSensorCoverage: number | null;
  dataCompleteness: WellnessDataCompleteness;
  syncStatus: WellnessSyncStatus;
  provenanceSummary: WellnessProvenance[];
  duplicateIgnoredCount: number;
  quarantinedConflictCount: number;
}

export interface WeeklyWellnessSummary {
  summarySchemaVersion: '1.0.0';
  startDate: string;
  endDate: string;
  timezone: string;
  wearerRef: string;
  totalReminders: number;
  totalAcknowledged: number;
  totalSnoozed: number;
  totalDismissed: number;
  totalConfirmedRest: number;
  dailyDistribution: Record<string, number>;
  validSensorCoverage: number | null;
  daysWithData: number;
  missingDays: string[];
  isPartialWeek: boolean;
  dailySummaries: DailyWellnessSummary[];
}

export type DeviceConnectionState =
  | 'not_linked'
  | 'connected'
  | 'disconnected'
  | 'sync_pending'
  | 'data_unavailable'
  | 'demonstration_mode';

export interface WellnessDeviceStatus {
  wearerRef: string;
  connectionState: DeviceConnectionState;
  provenance: WellnessProvenance;
  physicalIngestionEnabled: boolean;
  lastSyncAt: string | null;
  pendingEventsCount: number;
  note: string;
}

export interface WellnessConsentState {
  summaryAccessAllowed: boolean;
  collectionEnabled: boolean;
  syncEnabled: boolean;
  researchOptIn: boolean;
}

export interface WellnessSettings {
  wearerRef: string;
  timezone: string;
  reminderIntervalMs: number;
  restResetMs: number;
  cooldownMs: number;
  provenance: WellnessProvenance;
  syncedToPhysicalDevice: boolean;
  consent: WellnessConsentState;
}

export interface WellnessDeviceItem {
  id: string;
  label: string;
  source: 'SIMULATOR' | 'PHYSICAL';
  status: 'PAIRING' | 'ACTIVE' | 'REVOKED' | 'UNPAIRED' | 'LOST';
  pairedAt: string | null;
  lastSeenAt: string | null;
  lastSequence: number;
}

export interface DeduplicationResult {
  acceptedEvents: WellnessEvent[];
  duplicateIds: string[];
  quarantinedConflicts: Array<{ eventId: string; reason: string }>;
}

const ISO_TZ_RE = /(?:Z|[+-]\d{2}:\d{2})$/;

export function validateWellnessEvent(ev: WellnessEvent): void {
  if (ev.schemaVersion !== WELLNESS_EVENT_SCHEMA_VERSION) {
    throw new Error(`Unsupported schemaVersion: ${String(ev.schemaVersion)}`);
  }
  if (!ev.eventId || !ev.wearerRef) {
    throw new Error('eventId and wearerRef are required');
  }
  if (!ISO_TZ_RE.test(ev.occurredAt) || Number.isNaN(Date.parse(ev.occurredAt))) {
    throw new Error(`occurredAt must be timezone-aware ISO-8601: ${ev.occurredAt}`);
  }
  if (
    ev.receivedAt != null &&
    (!ISO_TZ_RE.test(ev.receivedAt) || Number.isNaN(Date.parse(ev.receivedAt)))
  ) {
    throw new Error(`receivedAt must be timezone-aware ISO-8601: ${ev.receivedAt}`);
  }
  if (!Number.isInteger(ev.deviceSeq) || ev.deviceSeq < 0) {
    throw new Error('deviceSeq must be a non-negative integer');
  }
  if (
    ['reminder_issued', 'reminder_acknowledged', 'reminder_snoozed', 'reminder_dismissed'].includes(
      ev.eventType,
    ) &&
    !ev.reminderId
  ) {
    throw new Error(`reminderId is required for ${ev.eventType}`);
  }
  if (ev.eventType === 'activity_estimate') {
    if (ev.provenance === 'physical') {
      throw new Error('activity_estimate is disabled for physical provenance');
    }
    if (!ev.activityEstimateLabel || !ev.modelVersion) {
      throw new Error('activity_estimate requires activityEstimateLabel and modelVersion');
    }
  }
  if (
    ev.eventType === 'sensor_availability' &&
    ev.coverageMs != null &&
    ev.expectedMs != null &&
    ev.coverageMs > ev.expectedMs
  ) {
    throw new Error('coverageMs cannot exceed expectedMs');
  }
}

function canonicalDigest(ev: WellnessEvent): string {
  const copy: Record<string, unknown> = { ...ev };
  delete copy.receivedAt;
  const keys = Object.keys(copy).sort();
  const normalized: Record<string, unknown> = {};
  for (const k of keys) normalized[k] = copy[k];
  return createHash('sha256').update(JSON.stringify(normalized)).digest('hex');
}

export function deduplicateWellnessEvents(events: readonly WellnessEvent[]): DeduplicationResult {
  const seen = new Map<string, { event: WellnessEvent; digest: string }>();
  const conflicted = new Set<string>();
  const duplicateIds: string[] = [];
  const quarantinedConflicts: Array<{ eventId: string; reason: string }> = [];

  for (const ev of events) {
    validateWellnessEvent(ev);
    const digest = canonicalDigest(ev);
    if (conflicted.has(ev.eventId)) {
      quarantinedConflicts.push({
        eventId: ev.eventId,
        reason: 'conflicting_payload_already_quarantined',
      });
      continue;
    }
    const prev = seen.get(ev.eventId);
    if (prev) {
      if (prev.digest === digest) {
        duplicateIds.push(ev.eventId);
      } else {
        conflicted.add(ev.eventId);
        seen.delete(ev.eventId);
        quarantinedConflicts.push({
          eventId: ev.eventId,
          reason: 'conflicting_payload_for_same_event_id',
        });
      }
    } else {
      seen.set(ev.eventId, { event: ev, digest });
    }
  }

  const acceptedEvents = [...seen.values()]
    .map((x) => x.event)
    .sort((a, b) => {
      const dt = Date.parse(a.occurredAt) - Date.parse(b.occurredAt);
      if (dt !== 0) return dt;
      if (a.deviceSeq !== b.deviceSeq) return a.deviceSeq - b.deviceSeq;
      return a.eventId.localeCompare(b.eventId);
    });

  return { acceptedEvents, duplicateIds, quarantinedConflicts };
}

export function aggregateDailyWellnessSummary(params: {
  events: readonly WellnessEvent[];
  wearerRef: string;
  summaryDate: string;
  timezone?: string;
}): DailyWellnessSummary {
  const timezone = params.timezone ?? DEFAULT_WELLNESS_TIMEZONE;
  const wearerEvents = params.events.filter((e) => e.wearerRef === params.wearerRef);
  const dedup = deduplicateWellnessEvents(wearerEvents);
  const canonical = aggregateCanonicalDaily({
    events: dedup.acceptedEvents.map(legacyEventToAggregatable),
    wearerRef: params.wearerRef,
    summaryDate: params.summaryDate,
    timezone,
    duplicateIgnoredCount: dedup.duplicateIds.length,
    quarantinedConflictCount: dedup.quarantinedConflicts.length,
  });
  return canonicalDailyToLegacy(canonical);
}

export function aggregateWeeklyWellnessSummary(params: {
  events: readonly WellnessEvent[];
  wearerRef: string;
  startDate: string;
  numDays?: number;
  timezone?: string;
}): WeeklyWellnessSummary {
  const numDays = params.numDays ?? 7;
  if (numDays < 1 || numDays > 7) throw new Error('numDays must be between 1 and 7');
  const timezone = params.timezone ?? DEFAULT_WELLNESS_TIMEZONE;
  const wearerEvents = params.events.filter((e) => e.wearerRef === params.wearerRef);
  const dedup = deduplicateWellnessEvents(wearerEvents);
  const canonical = aggregateCanonicalWeekly({
    events: dedup.acceptedEvents.map(legacyEventToAggregatable),
    wearerRef: params.wearerRef,
    startDate: params.startDate,
    numDays,
    timezone,
  });
  return canonicalWeeklyToLegacy(canonical);
}

export function buildSimulatedWellnessScenarios(wearerRef: string): WellnessEvent[] {
  // Deterministic SIMULATED scenario set spanning 2026-11-30..2026-12-06 (Africa/Tunis)
  return [
    {
      eventId: `${wearerRef}_d1_cov`,
      schemaVersion: '1.0.0',
      wearerRef,
      occurredAt: '2026-11-30T10:00:00+01:00',
      deviceSeq: 1,
      eventType: 'sensor_availability',
      provenance: 'simulated',
      validationState: 'valid',
      coverageMs: 28_800_000,
      expectedMs: 28_800_000,
      syncStatus: 'synced',
    },
    {
      eventId: `${wearerRef}_d1_rem1`,
      schemaVersion: '1.0.0',
      wearerRef,
      occurredAt: '2026-11-30T10:40:00+01:00',
      deviceSeq: 2,
      eventType: 'reminder_issued',
      reminderId: 'rem_d1_1',
      provenance: 'simulated',
      validationState: 'valid',
      syncStatus: 'synced',
    },
    {
      eventId: `${wearerRef}_d1_ack1`,
      schemaVersion: '1.0.0',
      wearerRef,
      occurredAt: '2026-11-30T10:41:00+01:00',
      deviceSeq: 3,
      eventType: 'reminder_acknowledged',
      reminderId: 'rem_d1_1',
      provenance: 'simulated',
      validationState: 'valid',
      syncStatus: 'synced',
    },
    {
      eventId: `${wearerRef}_d1_rest1`,
      schemaVersion: '1.0.0',
      wearerRef,
      occurredAt: '2026-11-30T10:43:00+01:00',
      deviceSeq: 4,
      eventType: 'confirmed_rest',
      provenance: 'simulated',
      validationState: 'valid',
      syncStatus: 'synced',
    },
    {
      eventId: `${wearerRef}_d1_rem2`,
      schemaVersion: '1.0.0',
      wearerRef,
      occurredAt: '2026-11-30T15:10:00+01:00',
      deviceSeq: 5,
      eventType: 'reminder_issued',
      reminderId: 'rem_d1_2',
      provenance: 'simulated',
      validationState: 'valid',
      syncStatus: 'synced',
    },
    {
      eventId: `${wearerRef}_d1_snooze2`,
      schemaVersion: '1.0.0',
      wearerRef,
      occurredAt: '2026-11-30T15:11:00+01:00',
      deviceSeq: 6,
      eventType: 'reminder_snoozed',
      reminderId: 'rem_d1_2',
      provenance: 'simulated',
      validationState: 'valid',
      syncStatus: 'synced',
    },
    // Duplicate of d1_rem2 (must be ignored by deduplication)
    {
      eventId: `${wearerRef}_d1_rem2`,
      schemaVersion: '1.0.0',
      wearerRef,
      occurredAt: '2026-11-30T15:10:00+01:00',
      receivedAt: '2026-11-30T18:00:00+01:00',
      deviceSeq: 5,
      eventType: 'reminder_issued',
      reminderId: 'rem_d1_2',
      provenance: 'simulated',
      validationState: 'valid',
      syncStatus: 'synced',
    },
    // Day 2: complete monitoring, zero reminders
    {
      eventId: `${wearerRef}_d2_cov`,
      schemaVersion: '1.0.0',
      wearerRef,
      occurredAt: '2026-12-01T12:00:00+01:00',
      deviceSeq: 7,
      eventType: 'sensor_availability',
      provenance: 'simulated',
      validationState: 'valid',
      coverageMs: 28_800_000,
      expectedMs: 28_800_000,
      syncStatus: 'synced',
    },
    // Day 3: midnight UTC crossing (2026-12-01T23:30:00Z = 2026-12-02T00:30:00+01:00) + partial coverage
    {
      eventId: `${wearerRef}_d3_cov`,
      schemaVersion: '1.0.0',
      wearerRef,
      occurredAt: '2026-12-01T23:30:00Z',
      deviceSeq: 8,
      eventType: 'sensor_availability',
      provenance: 'simulated',
      validationState: 'valid',
      coverageMs: 14_400_000,
      expectedMs: 28_800_000,
      syncStatus: 'partial',
    },
    {
      eventId: `${wearerRef}_d3_rem1`,
      schemaVersion: '1.0.0',
      wearerRef,
      occurredAt: '2026-12-01T23:35:00Z',
      deviceSeq: 9,
      eventType: 'reminder_issued',
      reminderId: 'rem_d3_1',
      provenance: 'simulated',
      validationState: 'valid',
      syncStatus: 'partial',
    },
  ];
}
