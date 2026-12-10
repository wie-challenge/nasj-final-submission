/**
 * Canonical wellness domain types (camelCase) for contract release 1.1.0.
 * Wire JSON is snake_case; see wire.ts. These types are intentionally independent of the
 * frozen W0 DTOs in ../wellness.ts.
 */

export const WELLNESS_CONTRACT_RELEASE = '1.1.0' as const;
export const CANONICAL_EVENT_SCHEMA_VERSION = '1.1.0' as const;
export const CANONICAL_SUMMARY_SCHEMA_VERSION = '1.1.0' as const;
export const CANONICAL_ALGORITHM_VERSION = 'wellness-aggregation/1.1.0' as const;
export const CANONICAL_DIGEST_ALGORITHM = 'jcs-sha256' as const;
export const CANONICAL_DEFAULT_TIMEZONE = 'Africa/Tunis' as const;
export const WELLNESS_MAX_SAFE_INTEGER = 9_007_199_254_740_991 as const;

export type CanonicalEventType =
  | 'reminder_issued'
  | 'reminder_acknowledged'
  | 'reminder_snoozed'
  | 'reminder_dismissed'
  | 'confirmed_rest'
  | 'sensor_availability'
  | 'activity_estimate'
  | 'device_sync';

export const CANONICAL_EVENT_TYPES: readonly CanonicalEventType[] = [
  'reminder_issued',
  'reminder_acknowledged',
  'reminder_snoozed',
  'reminder_dismissed',
  'confirmed_rest',
  'sensor_availability',
  'activity_estimate',
  'device_sync',
];

export type CanonicalProvenance = 'physical' | 'simulated' | 'research';
export const CANONICAL_PROVENANCES: readonly CanonicalProvenance[] = [
  'physical',
  'simulated',
  'research',
];

export type CanonicalValidationState = 'valid' | 'invalid' | 'unverified';
export type CanonicalEventSyncStatus = 'synced' | 'pending' | 'partial' | 'offline';
export type CanonicalSummarySyncStatus = CanonicalEventSyncStatus | 'unknown';
export type CanonicalDataCompleteness =
  | 'complete'
  | 'partial'
  | 'insufficient_data'
  | 'no_reminders';
export type CanonicalActivityLabel =
  | 'walking'
  | 'manual_work_proxy'
  | 'stationary_proxy'
  | 'other'
  | 'unknown';
export type CanonicalSensorStatus = 'ok' | 'unavailable' | 'fault' | 'uninitialized';
export type CanonicalSignalQuality = 'good' | 'degraded' | 'poor' | 'unknown';

export interface CanonicalDeviceDescriptor {
  deviceId: string;
  model: string;
  firmwareVersion: string;
  hardwareRevision?: string | null;
}

export interface ReminderPayload {
  reminderId: string;
  reminderReason?: 'inactivity' | 'manual' | 'scheduled' | 'unknown';
  scheduledAt?: string | null;
}

export interface ConfirmedRestPayload {
  source: 'explicit_user' | 'explicit_device_button';
  restStartAt?: string | null;
  restEndAt?: string | null;
  durationMs?: number | null;
}

export interface SensorAvailabilityPayload {
  sensorStatus: CanonicalSensorStatus;
  signalQuality: CanonicalSignalQuality;
  intervalStartAt?: string | null;
  intervalEndAt?: string | null;
  coveredMs?: number | null;
  expectedMs?: number | null;
  missingIntervals?: number | null;
  sampleRateHz?: number | null;
  sampleRateUnit?: 'hz';
}

export interface ActivityEstimatePayload {
  label: CanonicalActivityLabel;
  modelVersion: string;
  windowStartAt: string;
  windowEndAt: string;
  confidenceBp?: number | null;
  sensorsUsed?: Array<'accelerometer' | 'gyroscope'>;
}

export interface DeviceSyncPayload {
  syncStatus: CanonicalEventSyncStatus;
  pendingEventsCount: number;
  lastSyncAt?: string | null;
}

export type CanonicalEventPayload =
  | ReminderPayload
  | ConfirmedRestPayload
  | SensorAvailabilityPayload
  | ActivityEstimatePayload
  | DeviceSyncPayload;

export interface CanonicalDeviceEvent {
  eventId: string;
  eventSchemaVersion: typeof CANONICAL_EVENT_SCHEMA_VERSION;
  eventType: CanonicalEventType;
  device: CanonicalDeviceDescriptor;
  wearerRefClaimed?: string | null;
  provenanceClaimed: CanonicalProvenance;
  occurredAt: string;
  receivedAt?: string | null;
  deviceSeq: number;
  bootId: string;
  monotonicMs?: number | null;
  clockUncertaintyMs?: number | null;
  syncStatus?: CanonicalEventSyncStatus | null;
  eventPayload: CanonicalEventPayload;
  extensions?: Record<string, unknown>;
}

export interface CanonicalServerEnvelope {
  acceptedEventId: string;
  receivedAt: string;
  acceptedAt: string;
  nodeId: string;
  wearerRef: string;
  provenanceAssigned: CanonicalProvenance;
  validationState: CanonicalValidationState;
  canonicalDigestSha256: string;
  digestAlgorithm: typeof CANONICAL_DIGEST_ALGORITHM;
  source: 'device' | 'simulator' | 'research_import';
  identity: {
    wearerRefClaimed: string | null;
    claimVerified: boolean;
    verifiedBy: 'pairing' | 'session' | 'research_consent' | 'simulator_marker' | null;
  };
}

export interface CanonicalAcceptedEvent {
  event: CanonicalDeviceEvent;
  server: CanonicalServerEnvelope;
}

export type ProcessingOutcome =
  | 'accepted'
  | 'duplicate_ignored'
  | 'conflict_quarantined'
  | 'rejected';

export type ProcessingReasonCode =
  | 'none'
  | 'duplicate_identical'
  | 'conflicting_payload'
  | 'schema_invalid'
  | 'semantic_invalid'
  | 'unsupported_version'
  | 'unauthorized_identity'
  | 'sequence_gap'
  | 'clock_uncertainty_exceeded';

export interface CanonicalProcessingResult {
  resultSchemaVersion: typeof CANONICAL_EVENT_SCHEMA_VERSION;
  resultId: string;
  eventId: string;
  wearerRef: string;
  outcome: ProcessingOutcome;
  reasonCode: ProcessingReasonCode;
  canonicalDigestSha256?: string | null;
  acceptedEventId?: string | null;
  processor: { name: string; version: string };
  processedAt: string;
  diagnostics?: { jsonPointer?: string; detail?: string };
}

export interface CanonicalDeduplicationResult {
  acceptedEvents: CanonicalDeviceEvent[];
  duplicateIds: string[];
  quarantinedConflicts: Array<{ eventId: string; reason: string }>;
  sequenceGaps: Array<{
    deviceId: string;
    bootId: string;
    afterSequence: number;
    nextSequence: number;
  }>;
}

/** Normalized input to summary aggregation. Derived from an accepted event or a legacy DTO. */
export interface AggregatableEvent {
  eventId: string;
  eventType: CanonicalEventType;
  wearerRef: string;
  occurredAt: string;
  deviceSeq: number;
  provenance: CanonicalProvenance;
  validationState: CanonicalValidationState;
  syncStatus?: CanonicalEventSyncStatus | null;
  reminderId?: string | null;
  coverageMs?: number | null;
  expectedMs?: number | null;
  intervalStartAt?: string | null;
  intervalEndAt?: string | null;
}

export interface CanonicalCoverage {
  coveredMs: number;
  expectedMs: number;
  method: 'interval_union' | 'scalar_sum' | 'mixed' | 'none';
}

export interface CanonicalProcessor {
  name: 'website-typescript' | 'ai-backend-python' | 'iot-simulator';
  version: string;
  algorithmVersion: typeof CANONICAL_ALGORITHM_VERSION;
}

export interface CanonicalDailySummary {
  summarySchemaVersion: typeof CANONICAL_SUMMARY_SCHEMA_VERSION;
  summaryDate: string;
  timezone: string;
  wearerRef: string;
  intervalSemantics: 'half_open_local_day';
  reminderCount: number;
  acknowledgedCount: number;
  distinctAcknowledgedReminders: number;
  snoozedCount: number;
  distinctSnoozedReminders: number;
  dismissedCount: number;
  confirmedRestCount: number;
  coverage: CanonicalCoverage;
  validSensorCoverage: number | null;
  dataCompleteness: CanonicalDataCompleteness;
  syncStatus: CanonicalSummarySyncStatus;
  provenanceSummary: CanonicalProvenance[];
  duplicateIgnoredCount: number;
  quarantinedConflictCount: number;
  processor: CanonicalProcessor;
}

export interface CanonicalWeeklySummary {
  summarySchemaVersion: typeof CANONICAL_SUMMARY_SCHEMA_VERSION;
  period: {
    kind: 'calendar_week' | 'rolling_days';
    startDate: string;
    endDate: string;
    days: number;
  };
  timezone: string;
  wearerRef: string;
  totalReminders: number;
  totalAcknowledged: number;
  totalSnoozed: number;
  totalDismissed: number;
  totalConfirmedRest: number;
  dailyDistribution: Record<string, number>;
  coverage: {
    coveredMs: number;
    expectedMs: number;
    method: 'sum_of_daily_durations';
  };
  validSensorCoverage: number | null;
  daysWithData: number;
  missingDays: string[];
  isPartialWeek: boolean;
  provenanceSummary: CanonicalProvenance[];
  dailySummaries: CanonicalDailySummary[];
  processor: CanonicalProcessor;
}
