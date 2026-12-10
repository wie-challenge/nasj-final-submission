import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import { assistantEventSchema } from '@nasj/contracts';

// Events written by the Python worker's tests (ai-backend/tests/fixtures). Both repositories
// sit side by side in a local checkout; the test skips when the AI backend is not present.
const fixture = fileURLToPath(
  new URL('../../../../../ai-backend/tests/fixtures/assistant_v1_events.json', import.meta.url),
);

test('every event the Python worker can emit passes the website contract', {
  skip: !existsSync(fixture) && 'ai-backend checkout not found next to website',
}, () => {
  const events: unknown[] = JSON.parse(readFileSync(fixture, 'utf8'));
  assert.ok(events.length > 0);
  for (const event of events) {
    const parsed = assistantEventSchema.safeParse(event);
    assert.ok(parsed.success, `Rejected worker event: ${JSON.stringify(event)}`);
  }
});

test('an unknown provider label is still rejected', () => {
  const parsed = assistantEventSchema.safeParse({
    version: 1,
    requestId: '11111111-1111-4111-8111-111111111111',
    seq: 1,
    type: 'done',
    provider: 'openai_compatible',
  });
  assert.equal(parsed.success, false);
});
