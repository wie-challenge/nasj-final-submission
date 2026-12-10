import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  DEMO_ARTISANES,
  DEMO_MILESTONES,
  DEMO_QUANTITY,
} from '../src/components/landing-v2/playground/demo-data';
import {
  allocate,
  canReach,
  capacityFor,
  clampQuantity,
  coveredPieces,
  declaredTotal,
  demoReducer,
  DEMO_STEPS,
  formatTnd,
  initialDemoState,
  quote,
  type DemoState,
} from '../src/components/landing-v2/playground/demo-state';

const acceptAll = (state: DemoState) =>
  DEMO_ARTISANES.reduce(
    (current, artisane) =>
      demoReducer(current, { type: 'decide', artisaneId: artisane.id, decision: 'accepted' }),
    state,
  );

test('quantity is clamped to the demo range and step', () => {
  assert.equal(clampQuantity(3), DEMO_QUANTITY.min);
  assert.equal(clampQuantity(1000), DEMO_QUANTITY.max);
  assert.equal(clampQuantity(44), 40);
  assert.equal(clampQuantity(Number.NaN), DEMO_QUANTITY.initial);
});

test('declared capacity scales with the delivery window and never over-allocates', () => {
  const state = initialDemoState();
  assert.equal(capacityFor(DEMO_ARTISANES[0], 6), DEMO_ARTISANES[0].declaredPieces);
  assert.equal(capacityFor(DEMO_ARTISANES[0], 3), DEMO_ARTISANES[0].declaredPieces / 2);
  for (const item of allocate(state, false)) assert.ok(item.pieces <= item.capacity);
  assert.equal(coveredPieces(state, false), state.quantity);
  assert.equal(declaredTotal(6), 90);
});

test('an order larger than declared capacity cannot move past the capacity step', () => {
  let state = initialDemoState();
  state = demoReducer(state, { type: 'setQuantity', quantity: 120 });
  state = demoReducer(state, { type: 'next' });
  assert.equal(DEMO_STEPS[state.step], 'capacity');
  state = demoReducer(state, { type: 'next' });
  assert.equal(DEMO_STEPS[state.step], 'capacity', 'blocked: 120 > 90 declared pieces');
  state = demoReducer(state, { type: 'setWeeks', weeks: 9 });
  state = demoReducer(state, { type: 'next' });
  assert.equal(DEMO_STEPS[state.step], 'offers', 'a longer window raises capacity to 135');
});

test('offers require enough voluntary acceptances; a decline is respected', () => {
  let state = initialDemoState();
  state = demoReducer(state, { type: 'goTo', step: 2 });
  assert.equal(DEMO_STEPS[state.step], 'offers');
  assert.equal(canReach(state, 3), false, 'nobody has accepted yet');
  state = acceptAll(state);
  state = demoReducer(state, { type: 'decide', artisaneId: 'a1', decision: 'declined' });
  assert.equal(allocate(state, true)[0].pieces, 0, 'a declining artisane is given no work');
  assert.equal(coveredPieces(state, true), 50);
  assert.equal(canReach(state, 3), true);
});

test('quotation lines add up exactly in millimes', () => {
  const state = initialDemoState();
  const q = quote(state);
  assert.equal(q.labour + q.materials + q.coordination, q.total);
  assert.equal(q.labour, 28_000 * 50);
  assert.equal(formatTnd(1_234_500), '1 234,500 TND');
  assert.equal(formatTnd(5), '0,005 TND');
});

test('milestones advance in order and receipt waits for the delivered step', () => {
  let state = acceptAll(initialDemoState());
  state = demoReducer(state, { type: 'goTo', step: 4 });
  assert.equal(DEMO_STEPS[state.step], 'production');
  for (let i = 0; i < 10; i += 1) state = demoReducer(state, { type: 'advanceMilestone' });
  assert.equal(state.milestone, DEMO_MILESTONES.length - 2, 'stops at Shipped');
  state = demoReducer(state, { type: 'next' });
  assert.equal(DEMO_STEPS[state.step], 'delivered');
  state = demoReducer(state, { type: 'advanceMilestone' });
  assert.equal(state.milestone, DEMO_MILESTONES.length - 1);
});

test('changing the request invalidates downstream progress, and reset restores the start', () => {
  let state = acceptAll(initialDemoState());
  state = demoReducer(state, { type: 'goTo', step: 4 });
  state = demoReducer(state, { type: 'advanceMilestone' });
  state = demoReducer(state, { type: 'setCraft', craftId: 'pottery' });
  assert.equal(state.milestone, -1);
  assert.ok(Object.values(state.decisions).every((d) => d === 'pending'));
  assert.ok(state.step <= 1);
  assert.deepEqual(demoReducer(state, { type: 'reset' }), initialDemoState());
});

test('project name is required and bounded', () => {
  let state = demoReducer(initialDemoState(), { type: 'setName', name: '   ' });
  assert.equal(demoReducer(state, { type: 'next' }).step, 0);
  state = demoReducer(state, { type: 'setName', name: 'x'.repeat(200) });
  assert.equal(state.projectName.length, 60);
});

test('the mergoum is symmetric, uses only brand colours and stays light', async () => {
  const { buildKilimRuns, kilimCell, KILIM_COLORS, KILIM_COLS, KILIM_ROWS } = await import(
    '../src/components/landing-v2/kilim-pattern'
  );
  for (let row = 0; row < KILIM_ROWS; row += 1)
    for (let col = 0; col < KILIM_COLS; col += 1) {
      assert.equal(kilimCell(row, col), kilimCell(KILIM_ROWS - 1 - row, col), 'top/bottom');
      assert.equal(kilimCell(row, col), kilimCell(row, KILIM_COLS - 1 - col), 'left/right');
      assert.ok(kilimCell(row, col) in KILIM_COLORS);
    }
  const runs = buildKilimRuns();
  assert.ok(runs.length < 500, `${runs.length} SVG rects`);
  for (const run of runs) assert.ok(run.col + run.span <= KILIM_COLS);
});
