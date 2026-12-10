import { randomUUID } from 'node:crypto';
import { HttpException, Inject, Injectable, Optional } from '@nestjs/common';
import {
  ASSISTANT_MAX_VOICE_SECONDS,
  ASSISTANT_VOICE_RATE,
  assistantTranscribeRequestSchema,
  assistantTranscriptEventSchema,
  type AssistantTranscribeInput,
  type AssistantTranscriptEvent,
  type AssistantTranscriptView,
} from '@nasj/contracts';
import { APP_CONFIG, type AppConfig } from '../../config/env.js';
import { fail } from '../../common/errors.js';
import type { Actor } from '../../common/identity.js';
import { logger } from '../../common/logging.js';
import { openBrokerTransport, TRANSCRIBE_QUEUE } from './assistant.transport.js';

export const MAX_VOICE_PER_HOUR = 30;
export const VOICE_TIMEOUT_MS = 20000;

/** Seconds of audio in a WAV that is exactly PCM 16-bit, mono, 16 kHz; null otherwise. */
export function wavSeconds(wav: Buffer): number | null {
  if (wav.length < 44 || wav.toString('latin1', 0, 4) !== 'RIFF') return null;
  if (wav.toString('latin1', 8, 12) !== 'WAVE') return null;
  let format = false;
  for (let at = 12; at + 8 <= wav.length; ) {
    const id = wav.toString('latin1', at, at + 4);
    const size = wav.readUInt32LE(at + 4);
    const body = at + 8;
    if (id === 'fmt ') {
      if (size < 16 || body + 16 > wav.length) return null;
      format =
        wav.readUInt16LE(body) === 1 && // PCM
        wav.readUInt16LE(body + 2) === 1 && // mono
        wav.readUInt32LE(body + 4) === ASSISTANT_VOICE_RATE &&
        wav.readUInt16LE(body + 14) === 16;
      if (!format) return null;
    } else if (id === 'data') {
      if (!format || size === 0 || body + size > wav.length) return null;
      return size / (ASSISTANT_VOICE_RATE * 2);
    }
    at = body + size + (size % 2);
  }
  return null;
}

type Transport = typeof openBrokerTransport<AssistantTranscriptEvent>;

// Turns a short recording into text for the user to edit. The audio passes through to the
// worker (ElevenLabs Scribe, then Nemotron Omni) and is never stored or logged.
@Injectable()
export class AssistantVoiceService {
  private readonly active = new Set<string>();
  private readonly recent = new Map<string, number[]>();
  constructor(
    @Inject(APP_CONFIG) private readonly config: AppConfig,
    @Optional()
    @Inject('ASSISTANT_VOICE_TRANSPORT')
    private readonly openTransport: Transport = openBrokerTransport,
  ) {}

  private spend(userId: string) {
    const now = Date.now();
    for (const [id, times] of this.recent) {
      const kept = times.filter((t) => t > now - 3600_000);
      if (kept.length) this.recent.set(id, kept);
      else this.recent.delete(id);
    }
    const times = this.recent.get(userId) ?? [];
    if (times.length >= MAX_VOICE_PER_HOUR) return false;
    this.recent.set(userId, [...times, now]);
    return true;
  }

  async transcribe(
    actor: Actor,
    input: AssistantTranscribeInput,
  ): Promise<AssistantTranscriptView> {
    const broker = this.config.ASSISTANT_AMQP_URL;
    if (!this.config.ASSISTANT_LIVE_ENABLED || !broker)
      fail(503, 'ASSISTANT_NOT_CONFIGURED', 'Voice input is not configured.');
    const seconds = wavSeconds(Buffer.from(input.audio, 'base64'));
    if (seconds === null || seconds < 0.3 || seconds > ASSISTANT_MAX_VOICE_SECONDS + 0.5)
      fail(400, 'VOICE_REJECTED', 'Record between 1 and 30 seconds, then try again.');
    if (this.active.has(actor.id) || this.active.size >= 20)
      fail(429, 'ASSISTANT_BUSY', 'Please wait for the last recording to finish.');
    if (!this.spend(actor.id))
      fail(429, 'VOICE_LIMIT', 'Too many recordings for now. Try again in an hour.');
    this.active.add(actor.id);
    const requestId = randomUUID();
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), VOICE_TIMEOUT_MS);
    let transport: Awaited<ReturnType<Transport>> | undefined;
    let outcome = 'unavailable';
    try {
      transport = await this.openTransport(broker, abort.signal, {
        queue: TRANSCRIBE_QUEUE,
        schema: assistantTranscriptEventSchema,
      });
      const opened = transport;
      const reply = await new Promise<AssistantTranscriptEvent>((resolve, reject) => {
        abort.signal.addEventListener('abort', () => reject(new Error('timeout')), { once: true });
        opened
          .start(
            requestId,
            assistantTranscribeRequestSchema.parse({
              version: 1,
              requestId,
              deadline: Date.now() + VOICE_TIMEOUT_MS,
              language: input.language,
              ...(input.force ? { force: true } : {}),
              audio: input.audio,
            }),
            resolve,
            () => reject(new Error('transport')),
          )
          .catch(reject);
      });
      if (reply.type === 'error') {
        outcome = reply.code;
        fail(503, 'ASSISTANT_UNAVAILABLE', 'Voice input is temporarily unavailable.');
      }
      outcome = `done:${reply.provider}`;
      return { text: reply.text };
    } catch (error) {
      if (abort.signal.aborted && outcome === 'unavailable') outcome = 'timeout';
      if (error instanceof HttpException) throw error;
      return fail(503, 'ASSISTANT_UNAVAILABLE', 'Voice input is temporarily unavailable.');
    } finally {
      clearTimeout(timer);
      this.active.delete(actor.id);
      logger.info({ requestId, outcome, seconds: Math.round(seconds) }, 'Nasouj voice finished');
      void transport?.close().catch(() => {});
    }
  }
}
