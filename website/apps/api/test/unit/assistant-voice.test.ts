import 'reflect-metadata';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { HttpException } from '@nestjs/common';
import {
  assistantTranscribeRequestSchema,
  assistantTranscribeSchema,
  type AssistantTranscriptEvent,
} from '@nasj/contracts';
import {
  AssistantVoiceService,
  MAX_VOICE_PER_HOUR,
  wavSeconds,
} from '../../src/modules/assistant/assistant-voice.service.js';
import {
  TRANSCRIBE_QUEUE,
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

function wav(seconds: number, { rate = 16000, channels = 1, bits = 16 } = {}) {
  const data = Math.round(seconds * rate) * channels * (bits / 8);
  const out = Buffer.alloc(44 + data);
  out.write('RIFF', 0, 'latin1');
  out.writeUInt32LE(36 + data, 4);
  out.write('WAVEfmt ', 8, 'latin1');
  out.writeUInt32LE(16, 16);
  out.writeUInt16LE(1, 20);
  out.writeUInt16LE(channels, 22);
  out.writeUInt32LE(rate, 24);
  out.writeUInt32LE(rate * channels * (bits / 8), 28);
  out.writeUInt16LE(channels * (bits / 8), 32);
  out.writeUInt16LE(bits, 34);
  out.write('data', 36, 'latin1');
  out.writeUInt32LE(data, 40);
  return out;
}
const input = (audio: Buffer, language: 'en' | 'fr' | 'ar' = 'ar') =>
  assistantTranscribeSchema.parse({ language, audio: audio.toString('base64') });
const status = async (promise: Promise<unknown>) => {
  try {
    await promise;
    return 0;
  } catch (error) {
    assert.ok(error instanceof HttpException);
    return error.getStatus();
  }
};

type Reply = (id: string) => AssistantTranscriptEvent | null;
function fakeTransport(reply: Reply) {
  const seen: { queue?: string; body?: unknown } = {};
  const open = (async (_url: string, _signal: AbortSignal, route?: { queue: string }) => {
    seen.queue = route?.queue;
    return {
      close: async () => {},
      start: async (id: string, body: unknown, emit: (e: AssistantTranscriptEvent) => void) => {
        seen.body = body;
        const event = reply(id);
        if (event) emit(event);
      },
    };
  }) as unknown as typeof openBrokerTransport<AssistantTranscriptEvent>;
  return { open, seen };
}
const transcript =
  (text: string): Reply =>
  (id) => ({
    version: 1,
    requestId: id,
    seq: 0,
    type: 'transcript',
    text,
    provider: 'elevenlabs',
  });

test('only short PCM 16-bit mono 16 kHz WAV is accepted', () => {
  assert.equal(wavSeconds(wav(2)), 2);
  assert.equal(wavSeconds(wav(1, { rate: 44100 })), null);
  assert.equal(wavSeconds(wav(1, { channels: 2 })), null);
  assert.equal(wavSeconds(wav(1, { bits: 8 })), null);
  assert.equal(
    wavSeconds(Buffer.from('\x1aE\xdf\xa3 webm audio, not a wav file at all......')),
    null,
  );
  const truncated = wav(2).subarray(0, 1000);
  assert.equal(wavSeconds(truncated), null);
  assert.equal(
    assistantTranscribeSchema.safeParse({ language: 'ar', audio: wav(31).toString('base64') })
      .success,
    false,
  );
});

test('a recording goes to the transcribe queue and comes back as text', async () => {
  const { open, seen } = fakeTransport(transcript('عسلامة، وين الكوموند NSJ-1008؟'));
  const service = new AssistantVoiceService(config(), open);
  const result = await service.transcribe(actor(), input(wav(3)));
  assert.deepEqual(result, { text: 'عسلامة، وين الكوموند NSJ-1008؟' });
  assert.equal(seen.queue, TRANSCRIBE_QUEUE);
  const body = assistantTranscribeRequestSchema.parse(seen.body);
  assert.equal(body.language, 'ar');
  assert.ok(body.deadline > Date.now());
});

test('bad audio, missing config and worker errors are refused safely', async () => {
  const { open } = fakeTransport(transcript('x'));
  const service = new AssistantVoiceService(config(), open);
  assert.equal(await status(service.transcribe(actor(), input(wav(1, { rate: 8000 })))), 400);
  assert.equal(await status(service.transcribe(actor(), input(wav(0.1)))), 400);
  const off = new AssistantVoiceService(config({ ASSISTANT_LIVE_ENABLED: 'false' }), open);
  assert.equal(await status(off.transcribe(actor(), input(wav(2)))), 503);
  const failing = fakeTransport((id) => ({
    version: 1,
    requestId: id,
    seq: 0,
    type: 'error',
    code: 'ASSISTANT_UNAVAILABLE',
  }));
  const broken = new AssistantVoiceService(config(), failing.open);
  assert.equal(await status(broken.transcribe(actor(), input(wav(2)))), 503);
});

test('recordings are limited per user per hour', async () => {
  const { open } = fakeTransport(transcript('ok'));
  const service = new AssistantVoiceService(config(), open);
  for (let i = 0; i < MAX_VOICE_PER_HOUR; i++) await service.transcribe(actor(), input(wav(1)));
  assert.equal(await status(service.transcribe(actor(), input(wav(1)))), 429);
  assert.deepEqual(await service.transcribe(actor('user-2'), input(wav(1))), { text: 'ok' });
});
