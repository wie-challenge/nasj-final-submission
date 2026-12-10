import { z } from 'zod';
import { deviceEventFromWire } from './wire.js';

/**
 * Zod wire schemas for contract 1.1.0. They mirror the published JSON Schemas and are
 * cross-checked against them on every shared fixture (AJV validates the JSON Schema, Zod
 * validates the same bytes). Free-form payload members are validated semantically by
 * deviceEventFromWire.
 */

const identifier = z
  .string()
  .min(1)
  .max(128)
  .regex(/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/);
const timestamp = z
  .string()
  .regex(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?(?:Z|[+-]\d{2}:\d{2})$/)
  .refine((value) => !Number.isNaN(Date.parse(value)), 'invalid RFC 3339 timestamp');
const timestampOrNull = timestamp.nullable();
const safeCount = z.number().int().min(0).max(9_007_199_254_740_991);
const safeCountOrNull = safeCount.nullable();
const eventType = z.enum([
  'reminder_issued',
  'reminder_acknowledged',
  'reminder_snoozed',
  'reminder_dismissed',
  'confirmed_rest',
  'sensor_availability',
  'activity_estimate',
  'device_sync',
]);
const provenance = z.enum(['physical', 'simulated', 'research']);
const syncStatusOrNull = z.enum(['synced', 'pending', 'partial', 'offline']).nullable();

const deviceSchema = z
  .object({
    device_id: identifier,
    model: z.string().min(1).max(64),
    firmware_version: z.string().min(1).max(64),
    hardware_revision: z.string().max(64).nullable().optional(),
  })
  .strict();

export const deviceEventWireSchema = z
  .object({
    event_id: identifier,
    event_schema_version: z.literal('1.1.0'),
    event_type: eventType,
    device: deviceSchema,
    wearer_ref_claimed: identifier.nullable().optional(),
    provenance_claimed: provenance,
    occurred_at: timestamp,
    received_at: timestampOrNull.optional(),
    device_seq: safeCount,
    boot_id: z
      .string()
      .min(1)
      .max(64)
      .regex(/^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/),
    monotonic_ms: safeCountOrNull.optional(),
    clock_uncertainty_ms: safeCountOrNull.optional(),
    sync_status: syncStatusOrNull.optional(),
    event_payload: z.record(z.string(), z.unknown()),
    extensions: z.record(z.string(), z.unknown()).optional(),
  })
  .strict()
  .superRefine((value, ctx) => {
    try {
      deviceEventFromWire(value);
    } catch (error) {
      ctx.addIssue({
        code: 'custom',
        message: error instanceof Error ? error.message : 'invalid device event',
      });
    }
  });

export const acceptedEventWireSchema = z
  .object({
    event: deviceEventWireSchema,
    server: z
      .object({
        accepted_event_id: identifier,
        received_at: timestamp,
        accepted_at: timestamp,
        node_id: z.string().min(1).max(128),
        wearer_ref: identifier,
        provenance_assigned: provenance,
        validation_state: z.enum(['valid', 'invalid', 'unverified']),
        canonical_digest_sha256: z.string().regex(/^[a-f0-9]{64}$/),
        digest_algorithm: z.literal('jcs-sha256'),
        source: z.enum(['device', 'simulator', 'research_import']),
        identity: z
          .object({
            wearer_ref_claimed: z.string().max(128).nullable(),
            claim_verified: z.boolean(),
            verified_by: z
              .enum(['pairing', 'session', 'research_consent', 'simulator_marker'])
              .nullable(),
          })
          .strict(),
      })
      .strict(),
  })
  .strict()
  .superRefine((value, ctx) => {
    if (value.server.provenance_assigned === 'physical' && !value.server.identity.claim_verified) {
      ctx.addIssue({ code: 'custom', message: 'physical provenance requires verified identity' });
    }
  });

const coverageSchema = z
  .object({
    covered_ms: safeCount,
    expected_ms: safeCount,
    method: z.enum(['interval_union', 'scalar_sum', 'mixed', 'none']),
  })
  .strict();

const processorSchema = z
  .object({
    name: z.enum(['website-typescript', 'ai-backend-python', 'iot-simulator']),
    version: z.string().min(1).max(64),
    algorithm_version: z.literal('wellness-aggregation/1.1.0'),
  })
  .strict();

export const dailySummaryWireSchema = z
  .object({
    summary_schema_version: z.literal('1.1.0'),
    summary_date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
    timezone: z.string().min(1).max(64),
    wearer_ref: z.string().min(1).max(128),
    interval_semantics: z.literal('half_open_local_day'),
    reminder_count: safeCount,
    acknowledged_count: safeCount,
    distinct_acknowledged_reminders: safeCount,
    snoozed_count: safeCount,
    distinct_snoozed_reminders: safeCount,
    dismissed_count: safeCount,
    confirmed_rest_count: safeCount,
    coverage: coverageSchema,
    valid_sensor_coverage: z.number().min(0).max(1).nullable(),
    data_completeness: z.enum(['complete', 'partial', 'insufficient_data', 'no_reminders']),
    sync_status: z.enum(['synced', 'pending', 'partial', 'offline', 'unknown']),
    provenance_summary: z.array(provenance),
    duplicate_ignored_count: safeCount,
    quarantined_conflict_count: safeCount,
    processor: processorSchema,
  })
  .strict()
  .superRefine((value, ctx) => {
    if ((value.coverage.expected_ms === 0) !== (value.valid_sensor_coverage === null)) {
      ctx.addIssue({
        code: 'custom',
        message: 'valid_sensor_coverage must be null if and only if expected_ms is zero',
      });
    }
    if (value.coverage.covered_ms > value.coverage.expected_ms) {
      ctx.addIssue({ code: 'custom', message: 'covered_ms cannot exceed expected_ms' });
    }
  });

export const weeklySummaryWireSchema = z
  .object({
    summary_schema_version: z.literal('1.1.0'),
    period: z
      .object({
        kind: z.enum(['calendar_week', 'rolling_days']),
        start_date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
        end_date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
        days: z.number().int().min(1).max(7),
      })
      .strict(),
    timezone: z.string().min(1).max(64),
    wearer_ref: z.string().min(1).max(128),
    total_reminders: safeCount,
    total_acknowledged: safeCount,
    total_snoozed: safeCount,
    total_dismissed: safeCount,
    total_confirmed_rest: safeCount,
    daily_distribution: z.record(z.string(), safeCount),
    coverage: z
      .object({
        covered_ms: safeCount,
        expected_ms: safeCount,
        method: z.literal('sum_of_daily_durations'),
      })
      .strict(),
    valid_sensor_coverage: z.number().min(0).max(1).nullable(),
    days_with_data: z.number().int().min(0).max(7),
    missing_days: z.array(z.string().regex(/^\d{4}-\d{2}-\d{2}$/)),
    is_partial_week: z.boolean(),
    provenance_summary: z.array(provenance),
    daily_summaries: z.array(dailySummaryWireSchema).min(1).max(7),
    processor: processorSchema,
  })
  .strict()
  .superRefine((value, ctx) => {
    if ((value.coverage.expected_ms === 0) !== (value.valid_sensor_coverage === null)) {
      ctx.addIssue({
        code: 'custom',
        message: 'valid_sensor_coverage must be null if and only if expected_ms is zero',
      });
    }
    if (value.daily_summaries.length !== value.period.days) {
      ctx.addIssue({ code: 'custom', message: 'daily_summaries length must equal period.days' });
    }
    const covered = value.daily_summaries.reduce((sum, day) => sum + day.coverage.covered_ms, 0);
    const expected = value.daily_summaries.reduce((sum, day) => sum + day.coverage.expected_ms, 0);
    if (value.coverage.covered_ms !== covered || value.coverage.expected_ms !== expected) {
      ctx.addIssue({ code: 'custom', message: 'weekly coverage must sum daily durations' });
    }
    const totals = value.daily_summaries.reduce(
      (acc, day) => ({
        reminders: acc.reminders + day.reminder_count,
        acknowledged: acc.acknowledged + day.acknowledged_count,
        snoozed: acc.snoozed + day.snoozed_count,
        dismissed: acc.dismissed + day.dismissed_count,
        rest: acc.rest + day.confirmed_rest_count,
      }),
      { reminders: 0, acknowledged: 0, snoozed: 0, dismissed: 0, rest: 0 },
    );
    if (
      value.total_reminders !== totals.reminders ||
      value.total_acknowledged !== totals.acknowledged ||
      value.total_snoozed !== totals.snoozed ||
      value.total_dismissed !== totals.dismissed ||
      value.total_confirmed_rest !== totals.rest
    ) {
      ctx.addIssue({ code: 'custom', message: 'weekly totals must sum daily summaries' });
    }
  });

export const deviceStatusWireSchema = z
  .object({
    status_schema_version: z.literal('1.1.0'),
    wearer_ref: z.string().min(1).max(128),
    connection_state: z.enum([
      'not_linked',
      'connected',
      'disconnected',
      'sync_pending',
      'data_unavailable',
      'demonstration_mode',
    ]),
    provenance: provenance,
    physical_ingestion_enabled: z.boolean(),
    sensor_status: z.enum(['ok', 'unavailable', 'fault', 'uninitialized']),
    last_sync_at: timestampOrNull,
    pending_events_count: safeCount,
    generated_at: timestamp,
    source: z.enum(['api', 'simulator']),
    note: z.string().max(512),
  })
  .strict();

export const settingsWireSchema = z
  .object({
    settings_schema_version: z.literal('1.1.0'),
    wearer_ref: z.string().min(1).max(128),
    timezone: z.string().min(1).max(64),
    reminder_interval_ms: safeCount.min(60_000).max(604_800_000),
    rest_reset_ms: safeCount.min(1_000).max(604_800_000),
    cooldown_ms: safeCount.max(604_800_000),
    provenance: provenance,
    synced_to_physical_device: z.boolean(),
    consent: z
      .object({
        summary_access_allowed: z.boolean(),
        collection_enabled: z.boolean(),
        sync_enabled: z.boolean(),
        research_opt_in: z.boolean(),
      })
      .strict(),
  })
  .strict();

export const processingResultWireSchema = z
  .object({
    result_schema_version: z.literal('1.1.0'),
    result_id: identifier,
    event_id: identifier,
    wearer_ref: z.string().min(1).max(128),
    outcome: z.enum(['accepted', 'duplicate_ignored', 'conflict_quarantined', 'rejected']),
    reason_code: z.enum([
      'none',
      'duplicate_identical',
      'conflicting_payload',
      'schema_invalid',
      'semantic_invalid',
      'unsupported_version',
      'unauthorized_identity',
      'sequence_gap',
      'clock_uncertainty_exceeded',
    ]),
    canonical_digest_sha256: z
      .string()
      .regex(/^[a-f0-9]{64}$/)
      .nullable()
      .optional(),
    accepted_event_id: z.string().min(1).max(128).nullable().optional(),
    processor: z
      .object({ name: z.string().min(1).max(64), version: z.string().min(1).max(64) })
      .strict(),
    processed_at: timestamp,
    diagnostics: z
      .object({
        json_pointer: z.string().max(512).optional(),
        detail: z.string().max(1024).optional(),
      })
      .strict()
      .optional(),
  })
  .strict();
