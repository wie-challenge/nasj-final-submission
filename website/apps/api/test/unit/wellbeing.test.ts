import assert from 'node:assert/strict';
import test from 'node:test';
import { homeOf, reading, stateOf } from '../../src/modules/market/wellbeing.service.js';

test('every reading of a scenario gives that state, at both ends of its range', () => {
  for (const scenario of ['FINE', 'NOT_OK', 'DANGER'] as const)
    for (const random of [() => 0, () => 0.5, () => 0.9999])
      assert.equal(stateOf(reading(scenario, random)), scenario);
});
test('one dangerous value is enough for danger', () => {
  const fine = reading('FINE', () => 0.5);
  for (const bad of [{ heartRate: 40 }, { heartRate: 150 }, { systolic: 80 }, { oxygen: 85 }])
    assert.equal(stateOf({ ...fine, ...bad }), 'DANGER');
});
test('a woman keeps the same place, near her region', () => {
  assert.deepEqual(homeOf('Nabeul', 'a1'), homeOf('Nabeul', 'a1'));
  assert.ok(Math.abs(homeOf('Nabeul', 'a1').latitude - 36.4561) < 0.02);
});
