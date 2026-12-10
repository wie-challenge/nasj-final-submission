import 'reflect-metadata';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { HttpException } from '@nestjs/common';
import {
  ASSISTANT_MAX_SPEAK_CHARS,
  assistantSpeakRequestSchema,
  assistantSpeakSchema,
  assistantSpeechEventSchema,
  type AssistantSpeechEvent,
} from '@nasj/contracts';
import {
  AssistantSpeechService,
  MAX_SPEAK_PER_HOUR,
} from '../../src/modules/assistant/assistant-speech.service.js';
import {
  decodeReply,
  SPEAK_QUEUE,
  type openBrokerTransport,
} from '../../src/modules/assistant/assistant.transport.js';
import type { Actor } from '../../src/common/identity.js';
import { validateEnvironment } from '../../src/config/env.js';

const config = (extra = {}) =>
  validateEnvironment({
    PUBLIC_APP_URL: 'http://localhost:3000',
    DATABASE_URL: 'postgresql://unused:unused@localhost/test',
    BETTER_AUTH_SECRET: 'a'.repeat(64),
    ASSISTANT_LIVE_ENABLED: 'true',
    ASSISTANT_AMQP_URL: 'amqp://unused:unused@localhost',
    ...extra,
  });
const actor = (id = 'user-1'): Actor => ({
  id,
  role: 'USER',
  sessionId: 'session-1',
  sessionCreatedAt: new Date(),
  sessionExpiresAt: new Date(Date.now() + 3600000),
});
const input = (text = 'عسلامة، أنا نسوج.') => assistantSpeakSchema.parse({ text });
const MP3 = Buffer.concat([Buffer.from('ID3'), Buffer.alloc(500)]).toString('base64');
const status = async (promise: Promise<unknown>) => {
  try {
    await promise;
    return 0;
  } catch (error) {
    assert.ok(error instanceof HttpException);
    return error.getStatus();
  }
};

type Reply = (id: string) => AssistantSpeechEvent | null;
function fakeTransport(reply: Reply) {
  const seen: { queue?: string; maxBytes?: number; body?: unknown } = {};
  const open = (async (
    _url: string,
    _signal: AbortSignal,
    route?: { queue: string; maxBytes?: number },
  ) => {
    seen.queue = route?.queue;
    seen.maxBytes = route?.maxBytes;
    return {
      close: async () => {},
      start: async (id: string, body: unknown, emit: (e: AssistantSpeechEvent) => void) => {
        seen.body = body;
        const event = reply(id);
        if (event) emit(event);
      },
    };
  }) as unknown as typeof openBrokerTransport<AssistantSpeechEvent>;
  return { open, seen };
}
const speech: Reply = (id) => ({
  version: 1,
  requestId: id,
  seq: 0,
  type: 'speech',
  audio: MP3,
  format: 'mp3',
});

test('the text is limited and cleaned of surrounding space', () => {
  assert.equal(assistantSpeakSchema.parse({ text: '  hello  ' }).text, 'hello');
  assert.equal(assistantSpeakSchema.safeParse({ text: '   ' }).success, false);
  assert.equal(
    assistantSpeakSchema.safeParse({ text: 'x'.repeat(ASSISTANT_MAX_SPEAK_CHARS + 1) }).success,
    false,
  );
  assert.equal(assistantSpeakSchema.safeParse({ text: 'hi', voice: 'other' }).success, false);
});

test('an answer goes to the speak queue and comes back as MP3', async () => {
  const { open, seen } = fakeTransport(speech);
  const service = new AssistantSpeechService(config(), open);
  assert.deepEqual(await service.speak(actor(), input()), { audio: MP3, mime: 'audio/mpeg' });
  assert.equal(seen.queue, SPEAK_QUEUE);
  assert.ok((seen.maxBytes ?? 0) > 1_000_000);
  const body = assistantSpeakRequestSchema.parse(seen.body);
  assert.equal(body.text, 'عسلامة، أنا نسوج.');
  assert.ok(body.deadline > Date.now());
});

test('a speech reply larger than chat events is accepted only on its own route', () => {
  const event = Buffer.from(JSON.stringify(speech('7c9e6679-7425-40de-944b-e07fc1f90ae7')));
  const big = Buffer.concat([event.subarray(0, -1), Buffer.from(`${' '.repeat(30000)}}`)]);
  const id = '7c9e6679-7425-40de-944b-e07fc1f90ae7';
  assert.throws(() => decodeReply(assistantSpeechEventSchema, big, id, id));
  assert.equal(decodeReply(assistantSpeechEventSchema, big, id, id, 2_000_000)?.type, 'speech');
});

test('missing config and worker errors are refused safely', async () => {
  const { open } = fakeTransport(speech);
  const off = new AssistantSpeechService(config({ ASSISTANT_LIVE_ENABLED: 'false' }), open);
  assert.equal(await status(off.speak(actor(), input())), 503);
  const failing = fakeTransport((id) => ({
    version: 1,
    requestId: id,
    seq: 0,
    type: 'error',
    code: 'ASSISTANT_UNAVAILABLE',
  }));
  const broken = new AssistantSpeechService(config(), failing.open);
  assert.equal(await status(broken.speak(actor(), input())), 503);
});

test('answers read aloud are limited per user per hour', async () => {
  const { open } = fakeTransport(speech);
  const service = new AssistantSpeechService(config(), open);
  for (let i = 0; i < MAX_SPEAK_PER_HOUR; i++) await service.speak(actor(), input());
  assert.equal(await status(service.speak(actor(), input())), 429);
  assert.equal((await service.speak(actor('user-2'), input())).mime, 'audio/mpeg');
});
