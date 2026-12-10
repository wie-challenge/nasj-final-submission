import { canonicalDigest } from './jcs.js';
import type {
  AggregatableEvent,
  CanonicalAcceptedEvent,
  CanonicalCoverage,
  CanonicalDailySummary,
  CanonicalDataCompleteness,
  CanonicalDeduplicationResult,
  CanonicalDeviceEvent,
  CanonicalEventPayload,
  CanonicalEventSyncStatus,
  CanonicalEventType,
  CanonicalProcessor,
  CanonicalProvenance,
  CanonicalServerEnvelope,
  CanonicalSummarySyncStatus,
  CanonicalValidationState,
  CanonicalWeeklySummary,
} from './types.js';
import {
  WELLNESS_CONTRACT_RELEASE,
  CANONICAL_DIGEST_ALGORITHM,
  CANONICAL_EVENT_SCHEMA_VERSION,
  CANONICAL_EVENT_TYPES,
  CANONICAL_ALGORITHM_VERSION,
} from './types.js';

export const CANONICAL_WIRE_SCHEMA_FILES = {
  deviceEvent: 'device-event.schema.json',
  acceptedEvent: 'accepted-event.schema.json',
  processingResult: 'processing-result.schema.json',
  dailySummary: 'daily-summary.schema.json',
  weeklySummary: 'weekly-summary.schema.json',
  deviceStatus: 'device-status.schema.json',
  settings: 'settings.schema.json',
} as const;

type Wire = Record<string, unknown>;

const ISO_TZ_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?(?:Z|[+-]\d{2}:\d{2})$/;
const ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
const BOOT_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/;

export function isCanonicalTimestamp(value: unknown): value is string {
  return typeof value === 'string' && ISO_TZ_RE.test(value) && !Number.isNaN(Date.parse(value));
}

export function isCanonicalIdentifier(value: unknown): value is string {
  return typeof value === 'string' && ID_RE.test(value);
}

function assertSafeCount(value: number, name: string): void {
  if (!Number.isSafeInteger(value) || value < 0) {
    throw new Error(`${name} must be a non-negative safe integer`);
  }
}

function payloadToWire(event: CanonicalDeviceEvent): Wire {
  const payload = event.eventPayload as unknown as Record<string, unknown>;
  const out: Wire = {};
  const map: Record<string, string> = {
    reminderId: 'reminder_id',
    reminderReason: 'reminder_reason',
    scheduledAt: 'scheduled_at',
    source: 'source',
    restStartAt: 'rest_start_at',
    restEndAt: 'rest_end_at',
    durationMs: 'duration_ms',
    sensorStatus: 'sensor_status',
    signalQuality: 'signal_quality',
    intervalStartAt: 'interval_start_at',
    intervalEndAt: 'interval_end_at',
    coveredMs: 'covered_ms',
    expectedMs: 'expected_ms',
    missingIntervals: 'missing_intervals',
    sampleRateHz: 'sample_rate_hz',
    sampleRateUnit: 'sample_rate_unit',
    label: 'label',
    modelVersion: 'model_version',
    windowStartAt: 'window_start_at',
    windowEndAt: 'window_end_at',
    confidenceBp: 'confidence_bp',
    sensorsUsed: 'sensors_used',
    syncStatus: 'sync_status',
    pendingEventsCount: 'pending_events_count',
    lastSyncAt: 'last_sync_at',
  };
  for (const [camel, snake] of Object.entries(map)) {
    const value = payload[camel];
    if (value !== undefined) out[snake] = value;
  }
  return out;
}

function payloadFromWire(eventType: CanonicalEventType, wire: Wire): CanonicalEventPayload {
  const read = (snake: string, _camel: string) =>
    wire[snake] === undefined ? undefined : wire[snake];
  const common = {
    reminderId: read('reminder_id', 'reminderId') as string | undefined,
    reminderReason: read('reminder_reason', 'reminderReason') as never,
    scheduledAt: read('scheduled_at', 'scheduledAt') as string | null | undefined,
    source: read('source', 'source') as never,
    restStartAt: read('rest_start_at', 'restStartAt') as string | null | undefined,
    restEndAt: read('rest_end_at', 'restEndAt') as string | null | undefined,
    durationMs: read('duration_ms', 'durationMs') as number | null | undefined,
    sensorStatus: read('sensor_status', 'sensorStatus') as never,
    signalQuality: read('signal_quality', 'signalQuality') as never,
    intervalStartAt: read('interval_start_at', 'intervalStartAt') as string | null | undefined,
    intervalEndAt: read('interval_end_at', 'intervalEndAt') as string | null | undefined,
    coveredMs: read('covered_ms', 'coveredMs') as number | null | undefined,
    expectedMs: read('expected_ms', 'expectedMs') as number | null | undefined,
    missingIntervals: read('missing_intervals', 'missingIntervals') as number | null | undefined,
    sampleRateHz: read('sample_rate_hz', 'sampleRateHz') as number | null | undefined,
    sampleRateUnit: read('sample_rate_unit', 'sampleRateUnit') as 'hz' | undefined,
    label: read('label', 'label') as never,
    modelVersion: read('model_version', 'modelVersion') as string | undefined,
    windowStartAt: read('window_start_at', 'windowStartAt') as string | undefined,
    windowEndAt: read('window_end_at', 'windowEndAt') as string | undefined,
    confidenceBp: read('confidence_bp', 'confidenceBp') as number | null | undefined,
    sensorsUsed: read('sensors_used', 'sensorsUsed') as
      | Array<'accelerometer' | 'gyroscope'>
      | undefined,
    syncStatus: read('sync_status', 'syncStatus') as never,
    pendingEventsCount: read('pending_events_count', 'pendingEventsCount') as number | undefined,
    lastSyncAt: read('last_sync_at', 'lastSyncAt') as string | null | undefined,
  };
  const compact = <T extends Wire>(value: T): T => {
    const result: Wire = {};
    for (const [key, member] of Object.entries(value)) {
      if (member !== undefined) result[key] = member;
    }
    return result as T;
  };
  switch (eventType) {
    case 'reminder_issued':
    case 'reminder_acknowledged':
    case 'reminder_snoozed':
    case 'reminder_dismissed':
      return compact({
        reminderId: common.reminderId,
        reminderReason: common.reminderReason,
        scheduledAt: common.scheduledAt,
      }) as unknown as CanonicalEventPayload;
    case 'confirmed_rest':
      return compact({
        source: common.source,
        restStartAt: common.restStartAt,
        restEndAt: common.restEndAt,
        durationMs: common.durationMs,
      }) as unknown as CanonicalEventPayload;
    case 'sensor_availability':
      return compact({
        sensorStatus: common.sensorStatus,
        signalQuality: common.signalQuality,
        intervalStartAt: common.intervalStartAt,
        intervalEndAt: common.intervalEndAt,
        coveredMs: common.coveredMs,
        expectedMs: common.expectedMs,
        missingIntervals: common.missingIntervals,
        sampleRateHz: common.sampleRateHz,
        sampleRateUnit: common.sampleRateUnit,
      }) as unknown as CanonicalEventPayload;
    case 'activity_estimate':
      return compact({
        label: common.label,
        modelVersion: common.modelVersion,
        windowStartAt: common.windowStartAt,
        windowEndAt: common.windowEndAt,
        confidenceBp: common.confidenceBp,
        sensorsUsed: common.sensorsUsed,
      }) as unknown as CanonicalEventPayload;
    case 'device_sync':
      return compact({
        syncStatus: common.syncStatus,
        pendingEventsCount: common.pendingEventsCount,
        lastSyncAt: common.lastSyncAt,
      }) as unknown as CanonicalEventPayload;
  }
}

function deviceToWire(device: CanonicalDeviceEvent['device']): Wire {
  const out: Wire = {
    device_id: device.deviceId,
    model: device.model,
    firmware_version: device.firmwareVersion,
  };
  if (device.hardwareRevision !== undefined) out.hardware_revision = device.hardwareRevision;
  return out;
}

function deviceFromWire(wire: Wire): CanonicalDeviceEvent['device'] {
  return {
    deviceId: String(wire.device_id),
    model: String(wire.model),
    firmwareVersion: String(wire.firmware_version),
    hardwareRevision:
      wire.hardware_revision === undefined ? undefined : (wire.hardware_revision as string | null),
  };
}

/** Serialize a canonical device event to the canonical snake_case wire shape. */
export function deviceEventToWire(event: CanonicalDeviceEvent): Wire {
  const out: Wire = {
    event_id: event.eventId,
    event_schema_version: event.eventSchemaVersion,
    event_type: event.eventType,
    device: deviceToWire(event.device),
    wearer_ref_claimed: event.wearerRefClaimed ?? null,
    provenance_claimed: event.provenanceClaimed,
    occurred_at: event.occurredAt,
    device_seq: event.deviceSeq,
    boot_id: event.bootId ?? null,
    monotonic_ms: event.monotonicMs ?? null,
    clock_uncertainty_ms: event.clockUncertaintyMs ?? null,
    sync_status: event.syncStatus ?? null,
    event_payload: payloadToWire(event),
  };
  if (event.receivedAt !== undefined) out.received_at = event.receivedAt;
  if (event.extensions !== undefined) out.extensions = event.extensions;
  return out;
}

/** Parse canonical snake_case wire into a canonical device event, rejecting unknown members. */
export function deviceEventFromWire(wire: unknown): CanonicalDeviceEvent {
  if (typeof wire !== 'object' || wire === null || Array.isArray(wire)) {
    throw new Error('device event must be an object');
  }
  const value = wire as Wire;
  const allowed = new Set([
    'event_id',
    'event_schema_version',
    'event_type',
    'device',
    'wearer_ref_claimed',
    'provenance_claimed',
    'occurred_at',
    'received_at',
    'device_seq',
    'boot_id',
    'monotonic_ms',
    'clock_uncertainty_ms',
    'sync_status',
    'event_payload',
    'extensions',
  ]);
  for (const key of Object.keys(value)) {
    if (!allowed.has(key)) throw new Error(`unknown device event field: ${key}`);
  }
  if (!CANONICAL_EVENT_TYPES.includes(value.event_type as CanonicalEventType)) {
    throw new Error('invalid event_type');
  }
  const deviceWire = value.device;
  if (typeof deviceWire !== 'object' || deviceWire === null || Array.isArray(deviceWire)) {
    throw new Error('device must be an object');
  }
  const deviceRecord = deviceWire as Wire;
  const deviceKeys = new Set(['device_id', 'model', 'firmware_version', 'hardware_revision']);
  for (const key of Object.keys(deviceRecord)) {
    if (!deviceKeys.has(key)) throw new Error(`unknown device field: ${key}`);
  }
  if (
    typeof deviceRecord.device_id !== 'string' ||
    typeof deviceRecord.model !== 'string' ||
    typeof deviceRecord.firmware_version !== 'string' ||
    (deviceRecord.hardware_revision !== undefined &&
      deviceRecord.hardware_revision !== null &&
      typeof deviceRecord.hardware_revision !== 'string')
  ) {
    throw new Error('device fields have invalid types');
  }
  if (
    value.extensions !== undefined &&
    (typeof value.extensions !== 'object' ||
      value.extensions === null ||
      Array.isArray(value.extensions))
  ) {
    throw new Error('extensions must be an object');
  }
  if (
    typeof value.event_payload !== 'object' ||
    value.event_payload === null ||
    Array.isArray(value.event_payload)
  ) {
    throw new Error('event_payload must be an object');
  }
  const payloadKeys: Record<CanonicalEventType, readonly string[]> = {
    reminder_issued: ['reminder_id', 'reminder_reason', 'scheduled_at'],
    reminder_acknowledged: ['reminder_id', 'reminder_reason', 'scheduled_at'],
    reminder_snoozed: ['reminder_id', 'reminder_reason', 'scheduled_at'],
    reminder_dismissed: ['reminder_id', 'reminder_reason', 'scheduled_at'],
    confirmed_rest: ['source', 'rest_start_at', 'rest_end_at', 'duration_ms'],
    sensor_availability: [
      'sensor_status',
      'signal_quality',
      'interval_start_at',
      'interval_end_at',
      'covered_ms',
      'expected_ms',
      'missing_intervals',
      'sample_rate_hz',
      'sample_rate_unit',
    ],
    activity_estimate: [
      'label',
      'model_version',
      'window_start_at',
      'window_end_at',
      'confidence_bp',
      'sensors_used',
    ],
    device_sync: ['sync_status', 'pending_events_count', 'last_sync_at'],
  };
  for (const key of Object.keys(value.event_payload as Wire)) {
    if (!payloadKeys[value.event_type as CanonicalEventType].includes(key)) {
      throw new Error(`unknown ${String(value.event_type)} payload field: ${key}`);
    }
  }
  const event = {
    eventId: value.event_id,
    eventSchemaVersion: value.event_schema_version,
    eventType: value.event_type,
    device: deviceFromWire(value.device as Wire),
    wearerRefClaimed: value.wearer_ref_claimed as string | null | undefined,
    provenanceClaimed: value.provenance_claimed,
    occurredAt: value.occurred_at,
    receivedAt: value.received_at as string | null | undefined,
    deviceSeq: value.device_seq,
    bootId: value.boot_id as string,
    monotonicMs: value.monotonic_ms as number | null | undefined,
    clockUncertaintyMs: value.clock_uncertainty_ms as number | null | undefined,
    syncStatus: value.sync_status as CanonicalEventSyncStatus | null | undefined,
    eventPayload: payloadFromWire(
      value.event_type as CanonicalEventType,
      (value.event_payload ?? {}) as Wire,
    ),
    extensions: value.extensions as Record<string, unknown> | undefined,
  } as CanonicalDeviceEvent;
  assertCanonicalDeviceEvent(event);
  return event;
}

/** Structural and semantic validation of a canonical device event. */
export function assertCanonicalDeviceEvent(event: CanonicalDeviceEvent): void {
  if (event.eventSchemaVersion !== CANONICAL_EVENT_SCHEMA_VERSION) {
    throw new Error(`Unsupported event_schema_version: ${String(event.eventSchemaVersion)}`);
  }
  if (!CANONICAL_EVENT_TYPES.includes(event.eventType)) throw new Error('invalid event_type');
  if (!['physical', 'simulated', 'research'].includes(event.provenanceClaimed)) {
    throw new Error('invalid provenance_claimed');
  }
  if (!isCanonicalIdentifier(event.eventId)) throw new Error('invalid event_id');
  if (!event.device || !isCanonicalIdentifier(event.device.deviceId)) {
    throw new Error('invalid device_id');
  }
  if (typeof event.bootId !== 'string' || !BOOT_ID_RE.test(event.bootId)) {
    throw new Error('boot_id is required and must be a valid reboot scope');
  }
  if (!event.device.model || !event.device.firmwareVersion) {
    throw new Error('device model and firmware_version are required');
  }
  if (event.wearerRefClaimed != null && !isCanonicalIdentifier(event.wearerRefClaimed)) {
    throw new Error('invalid wearer_ref_claimed');
  }
  if (!isCanonicalTimestamp(event.occurredAt)) {
    throw new Error('occurred_at must be RFC 3339 with an explicit offset');
  }
  if (event.receivedAt != null && !isCanonicalTimestamp(event.receivedAt)) {
    throw new Error('received_at must be RFC 3339 with an explicit offset');
  }
  assertSafeCount(event.deviceSeq, 'device_seq');
  if (event.monotonicMs != null) assertSafeCount(event.monotonicMs, 'monotonic_ms');
  if (event.clockUncertaintyMs != null) {
    assertSafeCount(event.clockUncertaintyMs, 'clock_uncertainty_ms');
    if (event.clockUncertaintyMs > 86_400_000) throw new Error('clock_uncertainty_ms too large');
  }
  if (
    event.syncStatus != null &&
    !['synced', 'pending', 'partial', 'offline'].includes(event.syncStatus)
  ) {
    throw new Error('invalid sync_status');
  }
  const payload = event.eventPayload as unknown as Record<string, unknown>;
  const payloadKeys: Record<CanonicalEventType, readonly string[]> = {
    reminder_issued: ['reminderId', 'reminderReason', 'scheduledAt'],
    reminder_acknowledged: ['reminderId', 'reminderReason', 'scheduledAt'],
    reminder_snoozed: ['reminderId', 'reminderReason', 'scheduledAt'],
    reminder_dismissed: ['reminderId', 'reminderReason', 'scheduledAt'],
    confirmed_rest: ['source', 'restStartAt', 'restEndAt', 'durationMs'],
    sensor_availability: [
      'sensorStatus',
      'signalQuality',
      'intervalStartAt',
      'intervalEndAt',
      'coveredMs',
      'expectedMs',
      'missingIntervals',
      'sampleRateHz',
      'sampleRateUnit',
    ],
    activity_estimate: [
      'label',
      'modelVersion',
      'windowStartAt',
      'windowEndAt',
      'confidenceBp',
      'sensorsUsed',
    ],
    device_sync: ['syncStatus', 'pendingEventsCount', 'lastSyncAt'],
  };
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    throw new Error('event_payload must be an object');
  }
  for (const key of Object.keys(payload)) {
    if (!payloadKeys[event.eventType]?.includes(key)) {
      throw new Error(`unknown ${event.eventType} payload field: ${key}`);
    }
  }
  const requiresReminder = [
    'reminder_issued',
    'reminder_acknowledged',
    'reminder_snoozed',
    'reminder_dismissed',
  ].includes(event.eventType);
  if (requiresReminder && !isCanonicalIdentifier(payload.reminderId)) {
    throw new Error(`reminder_id is required for ${event.eventType}`);
  }
  if (
    'reminderReason' in payload &&
    !['inactivity', 'manual', 'scheduled', 'unknown'].includes(String(payload.reminderReason))
  ) {
    throw new Error('invalid reminder_reason');
  }
  if (
    'scheduledAt' in payload &&
    payload.scheduledAt != null &&
    !isCanonicalTimestamp(payload.scheduledAt)
  ) {
    throw new Error('scheduled_at must be a valid timestamp');
  }
  if (event.eventType === 'activity_estimate') {
    if (event.provenanceClaimed === 'physical') {
      throw new Error('activity_estimate is disabled for physical provenance');
    }
    if (
      typeof payload.modelVersion !== 'string' ||
      payload.modelVersion.length < 1 ||
      payload.modelVersion.length > 64
    ) {
      throw new Error('activity_estimate requires model_version');
    }
    if (
      !['walking', 'manual_work_proxy', 'stationary_proxy', 'other', 'unknown'].includes(
        String(payload.label),
      )
    ) {
      throw new Error('invalid activity estimate label');
    }
    if (
      !isCanonicalTimestamp(payload.windowStartAt) ||
      !isCanonicalTimestamp(payload.windowEndAt)
    ) {
      throw new Error('activity_estimate requires timestamped window bounds');
    }
    if (Date.parse(payload.windowEndAt as string) <= Date.parse(payload.windowStartAt as string)) {
      throw new Error('activity_estimate window must be non-empty');
    }
    if (payload.confidenceBp != null) {
      const confidence = payload.confidenceBp as number;
      if (!Number.isSafeInteger(confidence) || confidence < 0 || confidence > 10000) {
        throw new Error('confidence_bp must be an integer between 0 and 10000');
      }
    }
  }
  if (event.eventType === 'confirmed_rest') {
    if (payload.source !== 'explicit_user' && payload.source !== 'explicit_device_button') {
      throw new Error('confirmed_rest requires an explicit source');
    }
    const hasDuration = payload.durationMs != null;
    const hasBounds = payload.restStartAt != null && payload.restEndAt != null;
    if (!hasDuration && !hasBounds) throw new Error('confirmed_rest requires duration or bounds');
    if (hasDuration) assertSafeCount(payload.durationMs as number, 'duration_ms');
    if (hasBounds) {
      if (
        !isCanonicalTimestamp(payload.restStartAt) ||
        !isCanonicalTimestamp(payload.restEndAt) ||
        Date.parse(payload.restEndAt as string) <= Date.parse(payload.restStartAt as string)
      ) {
        throw new Error('confirmed_rest bounds must be a non-empty interval');
      }
    }
  }
  if (event.eventType === 'sensor_availability') {
    if (!['ok', 'unavailable', 'fault', 'uninitialized'].includes(String(payload.sensorStatus))) {
      throw new Error('invalid sensor_status');
    }
    if (!['good', 'degraded', 'poor', 'unknown'].includes(String(payload.signalQuality))) {
      throw new Error('invalid signal_quality');
    }
    const covered = payload.coveredMs as number | null | undefined;
    const expected = payload.expectedMs as number | null | undefined;
    if (covered != null) assertSafeCount(covered, 'covered_ms');
    if (expected != null) assertSafeCount(expected, 'expected_ms');
    if (payload.missingIntervals != null) {
      assertSafeCount(payload.missingIntervals as number, 'missing_intervals');
    }
    if (covered != null && expected != null && covered > expected) {
      throw new Error('covered_ms cannot exceed expected_ms');
    }
    if (payload.sampleRateHz != null) {
      const hz = payload.sampleRateHz as number;
      if (!Number.isSafeInteger(hz) || hz < 0 || hz > 1000) {
        throw new Error('invalid sample_rate_hz');
      }
      if (payload.sampleRateUnit !== 'hz') throw new Error('sample_rate_unit must be hz');
    }
    if (payload.sampleRateUnit != null && payload.sampleRateUnit !== 'hz') {
      throw new Error('invalid sample_rate_unit');
    }
    if (payload.intervalStartAt != null || payload.intervalEndAt != null) {
      if (
        !isCanonicalTimestamp(payload.intervalStartAt) ||
        !isCanonicalTimestamp(payload.intervalEndAt) ||
        Date.parse(payload.intervalEndAt as string) <= Date.parse(payload.intervalStartAt as string)
      ) {
        throw new Error('sensor interval must be a non-empty half-open interval');
      }
    }
  }
  if (event.eventType === 'device_sync') {
    if (!['synced', 'pending', 'partial', 'offline'].includes(String(payload.syncStatus))) {
      throw new Error('invalid device_sync status');
    }
    if (payload.pendingEventsCount == null) {
      throw new Error('device_sync requires pending_events_count');
    }
    assertSafeCount(payload.pendingEventsCount as number, 'pending_events_count');
  }
}

/** Digest scope: the wire device event without transport-only received_at. */
export function deviceEventDigestScope(event: CanonicalDeviceEvent): Wire {
  const wire = deviceEventToWire(event);
  delete wire.received_at;
  return wire;
}

export function canonicalEventDigest(event: CanonicalDeviceEvent): string {
  return canonicalDigest(deviceEventDigestScope(event));
}

export function buildAcceptedEvent(params: {
  event: CanonicalDeviceEvent;
  acceptedEventId: string;
  receivedAt: string;
  acceptedAt: string;
  nodeId: string;
  wearerRef: string;
  provenanceAssigned: CanonicalProvenance;
  validationState: CanonicalValidationState;
  source: CanonicalServerEnvelope['source'];
  identity: CanonicalServerEnvelope['identity'];
}): CanonicalAcceptedEvent {
  return {
    event: params.event,
    server: {
      acceptedEventId: params.acceptedEventId,
      receivedAt: params.receivedAt,
      acceptedAt: params.acceptedAt,
      nodeId: params.nodeId,
      wearerRef: params.wearerRef,
      provenanceAssigned: params.provenanceAssigned,
      validationState: params.validationState,
      canonicalDigestSha256: canonicalEventDigest(params.event),
      digestAlgorithm: CANONICAL_DIGEST_ALGORITHM,
      source: params.source,
      identity: params.identity,
    },
  };
}

export function acceptedEventToWire(accepted: CanonicalAcceptedEvent): Wire {
  const s = accepted.server;
  return {
    event: deviceEventToWire(accepted.event),
    server: {
      accepted_event_id: s.acceptedEventId,
      received_at: s.receivedAt,
      accepted_at: s.acceptedAt,
      node_id: s.nodeId,
      wearer_ref: s.wearerRef,
      provenance_assigned: s.provenanceAssigned,
      validation_state: s.validationState,
      canonical_digest_sha256: s.canonicalDigestSha256,
      digest_algorithm: s.digestAlgorithm,
      source: s.source,
      identity: {
        wearer_ref_claimed: s.identity.wearerRefClaimed,
        claim_verified: s.identity.claimVerified,
        verified_by: s.identity.verifiedBy,
      },
    },
  };
}

export function aggregatableFromAccepted(accepted: CanonicalAcceptedEvent): AggregatableEvent {
  const event = accepted.event;
  const payload = event.eventPayload as unknown as Record<string, unknown>;
  return {
    eventId: event.eventId,
    eventType: event.eventType,
    wearerRef: accepted.server.wearerRef,
    occurredAt: event.occurredAt,
    deviceSeq: event.deviceSeq,
    provenance: accepted.server.provenanceAssigned,
    validationState: accepted.server.validationState,
    syncStatus:
      event.syncStatus ??
      (event.eventType === 'device_sync' ? (payload.syncStatus as never) : null),
    reminderId: (payload.reminderId as string | undefined) ?? null,
    coverageMs: (payload.coveredMs as number | undefined) ?? null,
    expectedMs: (payload.expectedMs as number | undefined) ?? null,
    intervalStartAt: (payload.intervalStartAt as string | undefined) ?? null,
    intervalEndAt: (payload.intervalEndAt as string | undefined) ?? null,
  };
}

export function deduplicateCanonicalEvents(
  events: readonly CanonicalDeviceEvent[],
): CanonicalDeduplicationResult {
  const seen = new Map<string, { event: CanonicalDeviceEvent; digest: string }>();
  const conflicted = new Set<string>();
  const duplicateIds: string[] = [];
  const quarantinedConflicts: Array<{ eventId: string; reason: string }> = [];
  for (const event of events) {
    assertCanonicalDeviceEvent(event);
    const identity = JSON.stringify([event.device.deviceId, event.bootId, event.eventId]);
    const digest = canonicalEventDigest(event);
    if (conflicted.has(identity)) {
      quarantinedConflicts.push({
        eventId: event.eventId,
        reason: 'conflicting_payload_already_quarantined',
      });
      continue;
    }
    const previous = seen.get(identity);
    if (previous) {
      if (previous.digest === digest) {
        duplicateIds.push(event.eventId);
      } else {
        conflicted.add(identity);
        seen.delete(identity);
        quarantinedConflicts.push({
          eventId: event.eventId,
          reason: 'conflicting_payload_for_same_event_id',
        });
      }
    } else {
      seen.set(identity, { event, digest });
    }
  }
  const acceptedEvents = [...seen.values()]
    .map((entry) => entry.event)
    .sort((a, b) => {
      const byTime = Date.parse(a.occurredAt) - Date.parse(b.occurredAt);
      if (byTime !== 0) return byTime;
      if (a.deviceSeq !== b.deviceSeq) return a.deviceSeq - b.deviceSeq;
      return a.eventId.localeCompare(b.eventId);
    });
  const sequenceScopes = new Map<string, CanonicalDeviceEvent[]>();
  for (const event of acceptedEvents) {
    const scope = JSON.stringify([event.device.deviceId, event.bootId]);
    sequenceScopes.set(scope, [...(sequenceScopes.get(scope) ?? []), event]);
  }
  const sequenceGaps = [...sequenceScopes.values()].flatMap((scopeEvents) => {
    const ordered = [...scopeEvents].sort(
      (a, b) => a.deviceSeq - b.deviceSeq || a.eventId.localeCompare(b.eventId),
    );
    const gaps: CanonicalDeduplicationResult['sequenceGaps'] = [];
    for (let index = 1; index < ordered.length; index += 1) {
      const previous = ordered[index - 1];
      const next = ordered[index];
      if (next.deviceSeq > previous.deviceSeq + 1) {
        gaps.push({
          deviceId: previous.device.deviceId,
          bootId: previous.bootId,
          afterSequence: previous.deviceSeq,
          nextSequence: next.deviceSeq,
        });
      }
    }
    return gaps;
  });
  sequenceGaps.sort(
    (a, b) =>
      a.deviceId.localeCompare(b.deviceId) ||
      a.bootId.localeCompare(b.bootId) ||
      a.afterSequence - b.afterSequence,
  );
  return { acceptedEvents, duplicateIds, quarantinedConflicts, sequenceGaps };
}

function roundSix(value: number): number {
  return Math.round(value * 1_000_000) / 1_000_000;
}

function zoneOffsetMs(timezone: string, utcMs: number): number {
  if (timezone === 'UTC') return 0;
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: timezone,
    timeZoneName: 'longOffset',
  }).formatToParts(new Date(utcMs));
  const name = parts.find((part) => part.type === 'timeZoneName')?.value ?? 'GMT';
  if (name === 'GMT') return 0;
  const match = /^GMT([+-])(\d{2}):(\d{2})$/.exec(name);
  if (!match) throw new Error(`Unsupported timezone offset: ${name}`);
  const sign = match[1] === '-' ? -1 : 1;
  return sign * (Number(match[2]) * 60 + Number(match[3])) * 60_000;
}

function dateParts(date: string): [number, number, number] {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date);
  if (!match) throw new Error(`Invalid date YYYY-MM-DD: ${date}`);
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const probe = new Date(Date.UTC(year, month - 1, day));
  if (
    probe.getUTCFullYear() !== year ||
    probe.getUTCMonth() !== month - 1 ||
    probe.getUTCDate() !== day
  ) {
    throw new Error(`Invalid calendar date: ${date}`);
  }
  return [year, month, day];
}

export function addLocalDays(date: string, days: number): string {
  const [year, month, day] = dateParts(date);
  return new Date(Date.UTC(year, month - 1, day + days)).toISOString().slice(0, 10);
}

export function localDayBounds(timezone: string, date: string): [number, number] {
  const [year, month, day] = dateParts(date);
  const naive = Date.UTC(year, month - 1, day);
  let start = naive - zoneOffsetMs(timezone, naive);
  start = naive - zoneOffsetMs(timezone, start);
  const next = addLocalDays(date, 1);
  const [ny, nm, nd] = dateParts(next);
  const naiveNext = Date.UTC(ny, nm - 1, nd);
  let end = naiveNext - zoneOffsetMs(timezone, naiveNext);
  end = naiveNext - zoneOffsetMs(timezone, end);
  return [start, end];
}

function mergeIntervals(intervals: Array<[number, number]>): number {
  if (intervals.length === 0) return 0;
  const sorted = [...intervals].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  let total = 0;
  let [currentStart, currentEnd] = sorted[0]!;
  for (let index = 1; index < sorted.length; index += 1) {
    const [start, end] = sorted[index]!;
    if (start <= currentEnd) {
      currentEnd = Math.max(currentEnd, end);
    } else {
      total += Math.max(0, currentEnd - currentStart);
      currentStart = start;
      currentEnd = end;
    }
  }
  return total + Math.max(0, currentEnd - currentStart);
}

export interface CanonicalAggregationParams {
  events: readonly AggregatableEvent[];
  wearerRef: string;
  summaryDate: string;
  timezone?: string;
  duplicateIgnoredCount?: number;
  quarantinedConflictCount?: number;
  processor?: CanonicalDailySummary['processor'];
}

const DEFAULT_PROCESSOR: CanonicalDailySummary['processor'] = {
  name: 'website-typescript',
  version: WELLNESS_CONTRACT_RELEASE,
  algorithmVersion: CANONICAL_ALGORITHM_VERSION,
};

export function aggregateCanonicalDaily(params: CanonicalAggregationParams): CanonicalDailySummary {
  const timezone = params.timezone ?? 'Africa/Tunis';
  const [dayStart, dayEnd] = localDayBounds(timezone, params.summaryDate);
  const wearerEvents = params.events.filter((event) => event.wearerRef === params.wearerRef);
  const dayEvents = wearerEvents.filter((event) => {
    if (event.validationState !== 'valid') return false;
    const at = Date.parse(event.occurredAt);
    return at >= dayStart && at < dayEnd;
  });
  const coverageEvents = wearerEvents.filter((event) => {
    if (event.validationState !== 'valid' || event.eventType !== 'sensor_availability')
      return false;
    const eventAt = Date.parse(event.occurredAt);
    if (eventAt >= dayStart && eventAt < dayEnd) return true;
    if (!event.intervalStartAt || !event.intervalEndAt) return false;
    return Date.parse(event.intervalStartAt) < dayEnd && Date.parse(event.intervalEndAt) > dayStart;
  });

  let reminderCount = 0;
  let acknowledgedCount = 0;
  let snoozedCount = 0;
  let dismissedCount = 0;
  let confirmedRestCount = 0;
  const acknowledgedReminders = new Set<string>();
  const snoozedReminders = new Set<string>();

  let scalarCovered = 0;
  let scalarExpected = 0;
  const coveredIntervals: Array<[number, number]> = [];
  const expectedIntervals: Array<[number, number]> = [];

  for (const event of dayEvents) {
    switch (event.eventType) {
      case 'reminder_issued':
        reminderCount += 1;
        break;
      case 'reminder_acknowledged':
        acknowledgedCount += 1;
        if (event.reminderId) acknowledgedReminders.add(event.reminderId);
        break;
      case 'reminder_snoozed':
        snoozedCount += 1;
        if (event.reminderId) snoozedReminders.add(event.reminderId);
        break;
      case 'reminder_dismissed':
        dismissedCount += 1;
        break;
      case 'confirmed_rest':
        confirmedRestCount += 1;
        break;
      default:
        break;
    }
  }

  for (const event of coverageEvents) {
    if (event.intervalStartAt && event.intervalEndAt) {
      const start = Math.max(dayStart, Date.parse(event.intervalStartAt));
      const end = Math.min(dayEnd, Date.parse(event.intervalEndAt));
      if (end > start) {
        expectedIntervals.push([start, end]);
        const duration = end - start;
        const ratio =
          event.coverageMs != null && event.expectedMs != null && event.expectedMs > 0
            ? Math.min(1, event.coverageMs / event.expectedMs)
            : 1;
        coveredIntervals.push([start, start + Math.round(duration * ratio)]);
      }
    } else if (
      Date.parse(event.occurredAt) >= dayStart &&
      Date.parse(event.occurredAt) < dayEnd &&
      event.coverageMs != null &&
      event.expectedMs != null &&
      event.expectedMs > 0
    ) {
      scalarCovered += event.coverageMs;
      scalarExpected += event.expectedMs;
    }
  }

  const intervalCovered = mergeIntervals(coveredIntervals);
  const intervalExpected = mergeIntervals(expectedIntervals);
  const coveredMs = intervalCovered + scalarCovered;
  const expectedMs = intervalExpected + scalarExpected;
  const method: CanonicalCoverage['method'] =
    expectedMs === 0
      ? 'none'
      : intervalExpected > 0 && scalarExpected > 0
        ? 'mixed'
        : intervalExpected > 0
          ? 'interval_union'
          : 'scalar_sum';
  const validSensorCoverage = expectedMs > 0 ? roundSix(coveredMs / expectedMs) : null;

  const syncStates = new Set(
    dayEvents
      .map((event) => event.syncStatus)
      .filter((state): state is CanonicalEventSyncStatus => state != null),
  );
  let syncStatus: CanonicalSummarySyncStatus = 'unknown';
  if (syncStates.size === 1 && syncStates.has('offline')) syncStatus = 'offline';
  else if (syncStates.has('pending') || syncStates.has('partial') || syncStates.size > 1) {
    syncStatus = 'partial';
  } else if (syncStates.has('synced')) syncStatus = 'synced';

  let dataCompleteness: CanonicalDataCompleteness = 'complete';
  if (dayEvents.length === 0 || (validSensorCoverage !== null && validSensorCoverage < 0.25)) {
    dataCompleteness = 'insufficient_data';
  } else if (
    syncStatus === 'partial' ||
    syncStatus === 'offline' ||
    (validSensorCoverage !== null && validSensorCoverage < 0.8)
  ) {
    dataCompleteness = 'partial';
  } else if (reminderCount === 0) {
    dataCompleteness = 'no_reminders';
  }

  return {
    summarySchemaVersion: '1.1.0',
    summaryDate: params.summaryDate,
    timezone,
    wearerRef: params.wearerRef,
    intervalSemantics: 'half_open_local_day',
    reminderCount,
    acknowledgedCount,
    distinctAcknowledgedReminders: acknowledgedReminders.size,
    snoozedCount,
    distinctSnoozedReminders: snoozedReminders.size,
    dismissedCount,
    confirmedRestCount,
    coverage: { coveredMs, expectedMs, method },
    validSensorCoverage,
    dataCompleteness,
    syncStatus,
    provenanceSummary: [...new Set(dayEvents.map((event) => event.provenance))].sort(),
    duplicateIgnoredCount: params.duplicateIgnoredCount ?? 0,
    quarantinedConflictCount: params.quarantinedConflictCount ?? 0,
    processor: params.processor ?? DEFAULT_PROCESSOR,
  };
}

export interface CanonicalWeeklyParams {
  events: readonly AggregatableEvent[];
  wearerRef: string;
  startDate: string;
  numDays?: number;
  periodKind?: 'calendar_week' | 'rolling_days';
  timezone?: string;
  processor?: CanonicalProcessor;
}

export function aggregateCanonicalWeekly(params: CanonicalWeeklyParams): CanonicalWeeklySummary {
  const numDays = params.numDays ?? 7;
  if (!Number.isInteger(numDays) || numDays < 1 || numDays > 7) {
    throw new Error('numDays must be between 1 and 7');
  }
  const timezone = params.timezone ?? 'Africa/Tunis';
  const periodKind = params.periodKind ?? (numDays === 7 ? 'calendar_week' : 'rolling_days');
  const wearerEvents = params.events.filter((event) => event.wearerRef === params.wearerRef);
  const dailySummaries: CanonicalDailySummary[] = [];
  const dailyDistribution: Record<string, number> = {};
  const missingDays: string[] = [];
  let coveredMs = 0;
  let expectedMs = 0;
  const provenances = new Set<CanonicalProvenance>();

  for (let index = 0; index < numDays; index += 1) {
    const date = addLocalDays(params.startDate, index);
    const daily = aggregateCanonicalDaily({
      events: wearerEvents,
      wearerRef: params.wearerRef,
      summaryDate: date,
      timezone,
      processor: params.processor,
    });
    dailySummaries.push(daily);
    dailyDistribution[date] = daily.reminderCount;
    coveredMs += daily.coverage.coveredMs;
    expectedMs += daily.coverage.expectedMs;
    for (const provenance of daily.provenanceSummary) provenances.add(provenance);
    if (daily.dataCompleteness === 'insufficient_data') missingDays.push(date);
  }

  return {
    summarySchemaVersion: '1.1.0',
    period: {
      kind: periodKind,
      startDate: params.startDate,
      endDate: addLocalDays(params.startDate, numDays - 1),
      days: numDays,
    },
    timezone,
    wearerRef: params.wearerRef,
    totalReminders: dailySummaries.reduce((sum, day) => sum + day.reminderCount, 0),
    totalAcknowledged: dailySummaries.reduce((sum, day) => sum + day.acknowledgedCount, 0),
    totalSnoozed: dailySummaries.reduce((sum, day) => sum + day.snoozedCount, 0),
    totalDismissed: dailySummaries.reduce((sum, day) => sum + day.dismissedCount, 0),
    totalConfirmedRest: dailySummaries.reduce((sum, day) => sum + day.confirmedRestCount, 0),
    dailyDistribution,
    coverage: { coveredMs, expectedMs, method: 'sum_of_daily_durations' },
    validSensorCoverage: expectedMs > 0 ? roundSix(coveredMs / expectedMs) : null,
    daysWithData: numDays - missingDays.length,
    missingDays,
    isPartialWeek: numDays < 7 || missingDays.length > 0,
    provenanceSummary: [...provenances].sort(),
    dailySummaries,
    processor: params.processor ?? DEFAULT_PROCESSOR,
  };
}

function omitUndefined(record: Wire): Wire {
  const out: Wire = {};
  for (const [key, value] of Object.entries(record)) {
    if (value !== undefined) out[key] = value;
  }
  return out;
}

export function dailySummaryToWire(summary: CanonicalDailySummary): Wire {
  return omitUndefined({
    summary_schema_version: summary.summarySchemaVersion,
    summary_date: summary.summaryDate,
    timezone: summary.timezone,
    wearer_ref: summary.wearerRef,
    interval_semantics: summary.intervalSemantics,
    reminder_count: summary.reminderCount,
    acknowledged_count: summary.acknowledgedCount,
    distinct_acknowledged_reminders: summary.distinctAcknowledgedReminders,
    snoozed_count: summary.snoozedCount,
    distinct_snoozed_reminders: summary.distinctSnoozedReminders,
    dismissed_count: summary.dismissedCount,
    confirmed_rest_count: summary.confirmedRestCount,
    coverage: {
      covered_ms: summary.coverage.coveredMs,
      expected_ms: summary.coverage.expectedMs,
      method: summary.coverage.method,
    },
    valid_sensor_coverage: summary.validSensorCoverage,
    data_completeness: summary.dataCompleteness,
    sync_status: summary.syncStatus,
    provenance_summary: summary.provenanceSummary,
    duplicate_ignored_count: summary.duplicateIgnoredCount,
    quarantined_conflict_count: summary.quarantinedConflictCount,
    processor: {
      name: summary.processor.name,
      version: summary.processor.version,
      algorithm_version: summary.processor.algorithmVersion,
    },
  });
}

export function weeklySummaryToWire(summary: CanonicalWeeklySummary): Wire {
  return omitUndefined({
    summary_schema_version: summary.summarySchemaVersion,
    period: {
      kind: summary.period.kind,
      start_date: summary.period.startDate,
      end_date: summary.period.endDate,
      days: summary.period.days,
    },
    timezone: summary.timezone,
    wearer_ref: summary.wearerRef,
    total_reminders: summary.totalReminders,
    total_acknowledged: summary.totalAcknowledged,
    total_snoozed: summary.totalSnoozed,
    total_dismissed: summary.totalDismissed,
    total_confirmed_rest: summary.totalConfirmedRest,
    daily_distribution: summary.dailyDistribution,
    coverage: {
      covered_ms: summary.coverage.coveredMs,
      expected_ms: summary.coverage.expectedMs,
      method: summary.coverage.method,
    },
    valid_sensor_coverage: summary.validSensorCoverage,
    days_with_data: summary.daysWithData,
    missing_days: summary.missingDays,
    is_partial_week: summary.isPartialWeek,
    provenance_summary: summary.provenanceSummary,
    daily_summaries: summary.dailySummaries.map(dailySummaryToWire),
    processor: {
      name: summary.processor.name,
      version: summary.processor.version,
      algorithm_version: summary.processor.algorithmVersion,
    },
  });
}
