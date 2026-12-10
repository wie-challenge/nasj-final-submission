import assert from 'node:assert/strict';
import test from 'node:test';
import { advancedGate } from './advanced-gate.js';

const qualified = { eligible: true, reasons: [] };

test('advanced execution requires explicit operator approval', () => {
  assert.deepEqual(advancedGate({ approved: false, qualification: qualified }), {
    allowed: false,
    reasons: ['Explicit PERF_APPROVE_ADVANCED=yes approval is required.'],
  });
});

test('approval cannot override failed read-only preflight', () => {
  const result = advancedGate({
    approved: true,
    qualification: { eligible: false, reasons: ['Dirty candidate tree.'] },
  });
  assert.equal(result.allowed, false);
  assert.deepEqual(result.reasons, ['Dirty candidate tree.']);
});

test('advanced execution passes only with approval and a qualified runner', () => {
  assert.deepEqual(advancedGate({ approved: true, qualification: qualified }), {
    allowed: true,
    reasons: [],
  });
});
