import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readAssistantStream } from '../src/lib/assistant-stream';

const requestId = '12345678-1234-4234-8234-123456789abc';
const delta = { version: 1, requestId, seq: 0, type: 'delta', text: 'مرحبا à NASJ' };
const done = { version: 1, requestId, seq: 1, type: 'done', provider: 'fake' };
function stream(events: unknown[], bytewise = false) {
  const bytes = new TextEncoder().encode(`${events.map((e) => JSON.stringify(e)).join('\n')}\n`);
  return new Response(
    new ReadableStream({
      start(c) {
        if (bytewise) for (const b of bytes) c.enqueue(new Uint8Array([b]));
        else c.enqueue(bytes);
        c.close();
      },
    }),
    { headers: { 'Content-Type': 'application/x-ndjson' } },
  );
}
test('reads streaming NDJSON with split Arabic/French UTF-8 bytes', async () => {
  let text = '';
  await readAssistantStream(stream([delta, done], true), (d) => {
    text += d;
  });
  assert.equal(text, delta.text);
});
test('rejects truncated, cross-request, out-of-order, malformed and error streams', async () => {
  for (const events of [
    [delta],
    [delta, { ...done, requestId: '22345678-1234-4234-8234-123456789abc' }],
    [{ ...delta, seq: 1 }, done],
    [{ unknown: true }],
    [{ version: 1, requestId, seq: 0, type: 'error', code: 'ASSISTANT_UNAVAILABLE' }],
  ])
    await assert.rejects(readAssistantStream(stream(events), () => {}));
});

test('offers the guide only for recognized pre-stream 503 errors', async () => {
  await assert.rejects(
    readAssistantStream(
      Response.json({ code: 'ASSISTANT_NOT_CONFIGURED' }, { status: 503 }),
      () => {},
    ),
    { message: 'ASSISTANT_GUIDE_FALLBACK' },
  );
  await assert.rejects(
    readAssistantStream(
      Response.json({ code: 'ASSISTANT_UNAVAILABLE' }, { status: 503 }),
      () => {},
    ),
    { message: 'ASSISTANT_GUIDE_FALLBACK' },
  );
});

const status = { version: 1, requestId, seq: 0, type: 'status', stage: 'tool', tool: 'get_order' };
test('reports tool progress before the first text', async () => {
  const tools: string[] = [];
  let text = '';
  await readAssistantStream(
    stream([status, { ...delta, seq: 1 }, { ...done, seq: 2 }]),
    (d) => {
      text += d;
    },
    (tool) => tools.push(tool),
  );
  assert.deepEqual(tools, ['get_order']);
  assert.equal(text, delta.text);
});
test('reports reading an attached file, and refuses a reading status that names a tool', async () => {
  const seen: string[] = [];
  const reading = { version: 1, requestId, seq: 0, type: 'status', stage: 'reading' };
  await readAssistantStream(
    stream([reading, { ...delta, seq: 1 }, { ...done, seq: 2 }]),
    () => {},
    (activity) => seen.push(activity),
  );
  assert.deepEqual(seen, ['reading']);
  await assert.rejects(readAssistantStream(stream([{ ...reading, tool: 'get_order' }]), () => {}));
});
test('a failure after tool progress but before any text falls back to the guide', async () => {
  const failed = { version: 1, requestId, seq: 1, type: 'error', code: 'ASSISTANT_UNAVAILABLE' };
  await assert.rejects(
    readAssistantStream(stream([status, failed]), () => {}),
    {
      message: 'ASSISTANT_GUIDE_FALLBACK',
    },
  );
  const late = { ...failed, seq: 2 };
  await assert.rejects(
    readAssistantStream(stream([status, { ...delta, seq: 1 }, late]), () => {}),
    { message: 'ASSISTANT_UNAVAILABLE' },
  );
});

test('passes on a drawn gift idea image and refuses a malformed image id', async () => {
  const drawing = { ...status, tool: 'draw_gift_idea' };
  const image = { version: 1, requestId, seq: 1, type: 'image', id: 'cmidea0000000000000000001' };
  const images: string[] = [];
  let text = '';
  await readAssistantStream(
    stream([drawing, image, { ...delta, seq: 2 }, { ...done, seq: 3 }]),
    (d) => {
      text += d;
    },
    () => {},
    (id) => images.push(id),
  );
  assert.deepEqual(images, ['cmidea0000000000000000001']);
  assert.equal(text, delta.text);
  await assert.rejects(
    readAssistantStream(stream([{ ...image, seq: 0, id: '../../etc/passwd' }]), () => {}),
  );
});

test('passes on proposals for the user to confirm, at most three per answer', async () => {
  const action = {
    version: 1,
    requestId,
    seq: 0,
    type: 'action',
    action: {
      kind: 'cancel_order',
      orderId: 'id-NSJ-3',
      code: 'NSJ-3',
      title: 'Mugs',
      reason: 'Event moved',
    },
  };
  const seen: string[] = [];
  await readAssistantStream(
    stream([action, { ...delta, seq: 1 }, { ...done, seq: 2 }]),
    () => {},
    () => {},
    () => {},
    (a) => seen.push(a.kind),
  );
  assert.deepEqual(seen, ['cancel_order']);
  const four = [0, 1, 2, 3].map((seq) => ({ ...action, seq }));
  await assert.rejects(
    readAssistantStream(stream(four), () => {}),
    {
      message: 'INVALID_STREAM',
    },
  );
  // An action the contract does not know is refused.
  const forged = { ...action, action: { kind: 'checkout' } };
  await assert.rejects(readAssistantStream(stream([forged]), () => {}));
});
