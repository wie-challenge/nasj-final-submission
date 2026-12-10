import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import Ajv2020 from 'ajv/dist/2020.js';

import {
  aggregateCanonicalDaily,
  aggregateCanonicalWeekly,
  CANONICAL_ALGORITHM_VERSION,
  canonicalDigest,
  acceptedEventWireSchema,
  deviceEventWireSchema,
  dailySummaryWireSchema,
  weeklySummaryWireSchema,
  deviceStatusWireSchema,
  settingsWireSchema,
  processingResultWireSchema,
  dailySummaryToWire,
  deduplicateCanonicalEvents,
  deviceEventFromWire,
  WELLNESS_CONTRACT_RELEASE,
  weeklySummaryToWire,
} from '../dist/index.js';

const here = dirname(fileURLToPath(import.meta.url));
const CONTRACT_ROOT = join(here, '..', 'contracts', 'wellness');
const V1 = join(CONTRACT_ROOT, 'v1');
const FIXTURES = join(V1, 'fixtures');

const readJson = (path) => JSON.parse(readFileSync(path, 'utf8'));
const load = (relativePath) => readJson(join(FIXTURES, relativePath));

function sha256(bytes) {
  return createHash('sha256').update(bytes).digest('hex');
}

function walkJson(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) out.push(...walkJson(full));
    else if (name.endsWith('.json')) out.push(full);
  }
  return out;
}

function formatDate(value) {
  if (typeof value !== 'string') return false;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}

function formatDateTime(value) {
  if (typeof value !== 'string') return false;
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value)) {
    return false;
  }
  return !Number.isNaN(Date.parse(value));
}

const ajv = new Ajv2020({ allErrors: true, strict: false });
ajv.addFormat('date', { validate: formatDate });
ajv.addFormat('date-time', { validate: formatDateTime });

const schemaFiles = readdirSync(V1).filter((name) => name.endsWith('.schema.json'));
for (const name of schemaFiles) {
  ajv.addSchema(readJson(join(V1, name)));
}

function validator(schemaName) {
  return ajv.getSchema(`https://contracts.nasj.local/wellness/v1/${schemaName}`);
}

function stripProcessor(value) {
  if (Array.isArray(value)) return value.map(stripProcessor);
  if (value && typeof value === 'object') {
    const out = {};
    for (const [key, member] of Object.entries(value)) {
      out[key] =
        key === 'processor' && member && typeof member === 'object'
          ? { algorithm_version: member.algorithm_version }
          : stripProcessor(member);
    }
    return out;
  }
  return value;
}

const toAggregatable = (spec) => ({
  eventId: spec.event_id,
  eventType: spec.event_type,
  wearerRef: spec.wearer_ref,
  occurredAt: spec.occurred_at,
  deviceSeq: spec.device_seq,
  provenance: spec.provenance,
  validationState: spec.validation_state,
  syncStatus: spec.sync_status,
  reminderId: spec.reminder_id,
  coverageMs: spec.coverage_ms,
  expectedMs: spec.expected_ms,
  intervalStartAt: spec.interval_start_at,
  intervalEndAt: spec.interval_end_at,
});

test('vendored contract matches the committed manifest', () => {
  const manifest = readJson(join(V1, 'manifest.json'));
  assert.equal(manifest.release, WELLNESS_CONTRACT_RELEASE, 'pinned contract release drift');
  assert.equal(
    manifest.algorithm_version,
    CANONICAL_ALGORITHM_VERSION,
    'pinned aggregation algorithm version drift',
  );
  const listed = new Set();
  for (const entry of manifest.files) {
    const path = join(CONTRACT_ROOT, entry.path);
    const bytes = readFileSync(path);
    listed.add(path);
    assert.equal(sha256(bytes), entry.sha256, `checksum drift: ${entry.path}`);
    assert.equal(bytes.length, entry.bytes, `size drift: ${entry.path}`);
  }
  const candidates = schemaFiles.map((name) => join(V1, name)).concat(walkJson(FIXTURES));
  for (const path of candidates) {
    assert.ok(listed.has(path), `unlisted artifact: ${relative(CONTRACT_ROOT, path)}`);
  }
});

test('every valid fixture matches its published JSON Schema', () => {
  const index = readJson(join(FIXTURES, 'index.json'));
  for (const entry of index.fixtures) {
    if (!['map', 'array', 'object'].includes(entry.kind)) continue;
    const validate = validator(entry.schema);
    assert.ok(validate, `schema not registered: ${entry.schema}`);
    const payload = load(entry.path);
    if (entry.kind === 'map') {
      for (const [name, value] of Object.entries(payload)) {
        assert.ok(validate(value), `${entry.path}[${name}]: ${ajv.errorsText(validate.errors)}`);
      }
    } else if (entry.kind === 'array') {
      payload.forEach((value, index) => {
        assert.ok(validate(value), `${entry.path}[${index}]: ${ajv.errorsText(validate.errors)}`);
      });
    } else {
      assert.ok(validate(payload), `${entry.path}: ${ajv.errorsText(validate.errors)}`);
    }
  }
});

test('Zod/semantic parser accepts every valid device event', () => {
  const events = load('valid/device-events.json');
  for (const [name, event] of Object.entries(events)) {
    assert.equal(deviceEventWireSchema.safeParse(event).success, true, `Zod rejected ${name}`);
    assert.doesNotThrow(() => deviceEventFromWire(event), `valid/${name} was rejected`);
  }
});

test('Zod validates every other shared valid contract fixture', () => {
  for (const accepted of load('valid/accepted-events.json')) {
    assert.equal(acceptedEventWireSchema.safeParse(accepted).success, true);
  }
  for (const result of load('valid/processing-results.json')) {
    assert.equal(processingResultWireSchema.safeParse(result).success, true);
  }
  assert.equal(deviceStatusWireSchema.safeParse(load('valid/device-status.json')).success, true);
  assert.equal(settingsWireSchema.safeParse(load('valid/settings.json')).success, true);
  for (const testCase of load('aggregation/cases.json').cases) {
    if (testCase.kind === 'weekly') {
      assert.equal(
        weeklySummaryWireSchema.safeParse(testCase.expected).success,
        true,
        testCase.name,
      );
    } else {
      const days = testCase.kind === 'daily-multi' ? testCase.expected : [testCase.expected];
      for (const day of days) {
        assert.equal(dailySummaryWireSchema.safeParse(day).success, true, testCase.name);
      }
    }
  }
});

test('every invalid fixture is rejected by the JSON Schema or a semantic rule', () => {
  const { cases } = load('invalid/cases.json');
  for (const testCase of cases) {
    if (testCase.schema === 'accepted-event') {
      const validate = validator('accepted-event.schema.json');
      assert.equal(
        validate(testCase.accepted_event),
        false,
        `invalid/${testCase.name} passed JSON Schema`,
      );
      assert.equal(acceptedEventWireSchema.safeParse(testCase.accepted_event).success, false);
      continue;
    }
    if (testCase.schema === 'daily-summary') {
      const validate = validator('daily-summary.schema.json');
      assert.equal(validate(testCase.summary), false, `invalid/${testCase.name} was accepted`);
      continue;
    }
    const validate = validator('device-event.schema.json');
    if (testCase.validator === 'schema') {
      assert.equal(validate(testCase.event), false, `invalid/${testCase.name} passed JSON Schema`);
    }
    assert.throws(
      () => deviceEventFromWire(testCase.event),
      `invalid/${testCase.name} passed TypeScript validation`,
    );
  }
});

test('digest fixtures reproduce jcs-sha256 byte-for-byte', () => {
  const fixture = load('digests/events.json');
  for (const [name, event] of Object.entries(fixture.events)) {
    const scope = { ...event };
    delete scope.received_at;
    assert.equal(canonicalDigest(scope), fixture.digests[name], `digest drift for ${name}`);
  }
});

test('dedup fixtures reproduce the accepted/duplicate/quarantined split', () => {
  const { cases } = load('dedup/cases.json');
  for (const testCase of cases) {
    const events = testCase.events.map((event) => deviceEventFromWire(event));
    const result = deduplicateCanonicalEvents(events);
    const accepted = result.acceptedEvents.map((event) => event.eventId).sort();
    assert.deepEqual(accepted, [...testCase.expected.accepted_event_ids].sort());
    assert.deepEqual(result.duplicateIds, testCase.expected.duplicate_ids);
    assert.equal(
      result.quarantinedConflicts.length,
      testCase.expected.quarantined_conflicts.length,
    );
    assert.deepEqual(
      result.sequenceGaps.map((gap) => ({
        device_id: gap.deviceId,
        boot_id: gap.bootId,
        after_sequence: gap.afterSequence,
        next_sequence: gap.nextSequence,
      })),
      testCase.expected.sequence_gaps,
      `sequence gaps drift for ${testCase.name}`,
    );
  }
});

test('daily and weekly aggregation reproduce the goldens', () => {
  const { cases } = load('aggregation/cases.json');
  const wearer = 'wearer-001';
  for (const testCase of cases) {
    const events = testCase.events.map(toAggregatable);
    let actual;
    if (testCase.kind === 'daily') {
      actual = dailySummaryToWire(
        aggregateCanonicalDaily({ events, wearerRef: wearer, summaryDate: testCase.summary_date }),
      );
    } else if (testCase.kind === 'daily-multi') {
      actual = testCase.dates.map((date) =>
        dailySummaryToWire(
          aggregateCanonicalDaily({ events, wearerRef: wearer, summaryDate: date }),
        ),
      );
    } else {
      actual = weeklySummaryToWire(
        aggregateCanonicalWeekly({
          events,
          wearerRef: wearer,
          startDate: testCase.start_date,
          numDays: testCase.num_days,
          periodKind: testCase.period_kind,
        }),
      );
    }
    assert.deepEqual(stripProcessor(actual), stripProcessor(testCase.expected), testCase.name);
  }
});
