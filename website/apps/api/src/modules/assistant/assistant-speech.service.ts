import { randomUUID } from 'node:crypto';
import { HttpException, Inject, Injectable, Optional } from '@nestjs/common';
import {
  ASSISTANT_MAX_SPEECH_BYTES,
  assistantSpeakRequestSchema,
  assistantSpeechEventSchema,
  type AssistantSpeakInput,
  type AssistantSpeechEvent,
  type AssistantSpeechView,
} from '@nasj/contracts';
import { APP_CONFIG, type AppConfig } from '../../config/env.js';
import { fail } from '../../common/errors.js';
import type { Actor } from '../../common/identity.js';
import { logger } from '../../common/logging.js';
import { openBrokerTransport, SPEAK_QUEUE } from './assistant.transport.js';

export const MAX_SPEAK_PER_HOUR = 20;
export const SPEAK_TIMEOUT_MS = 25000;
// The worker's reply: base64 audio plus a small JSON envelope.
const MAX_REPLY_BYTES = 4 * Math.ceil(ASSISTANT_MAX_SPEECH_BYTES / 3) + 1024;

type Transport = typeof openBrokerTransport<AssistantSpeechEvent>;

// Reads one of Nasouj's answers aloud. The text goes to the worker (ElevenLabs) and the MP3
// comes back to the browser; neither is stored or logged.
@Injectable()
export class AssistantSpeechService {
  private readonly active = new Set<string>();
  private readonly recent = new Map<string, number[]>();
  constructor(
    @Inject(APP_CONFIG) private readonly config: AppConfig,
    @Optional()
    @Inject('ASSISTANT_SPEECH_TRANSPORT')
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
    if (times.length >= MAX_SPEAK_PER_HOUR) return false;
    this.recent.set(userId, [...times, now]);
    return true;
  }

  async speak(actor: Actor, input: AssistantSpeakInput): Promise<AssistantSpeechView> {
    const broker = this.config.ASSISTANT_AMQP_URL;
    if (!this.config.ASSISTANT_LIVE_ENABLED || !broker)
      fail(503, 'ASSISTANT_NOT_CONFIGURED', 'Listening is not configured.');
    if (this.active.has(actor.id) || this.active.size >= 20)
      fail(429, 'ASSISTANT_BUSY', 'Please wait for the last answer to load.');
    if (!this.spend(actor.id))
      fail(429, 'SPEAK_LIMIT', 'Too many answers read aloud for now. Try again in an hour.');
    this.active.add(actor.id);
    const requestId = randomUUID();
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), SPEAK_TIMEOUT_MS);
    let transport: Awaited<ReturnType<Transport>> | undefined;
    let outcome = 'unavailable';
    try {
      transport = await this.openTransport(broker, abort.signal, {
        queue: SPEAK_QUEUE,
        schema: assistantSpeechEventSchema,
        maxBytes: MAX_REPLY_BYTES,
      });
      const opened = transport;
      const reply = await new Promise<AssistantSpeechEvent>((resolve, reject) => {
        abort.signal.addEventListener('abort', () => reject(new Error('timeout')), { once: true });
        opened
          .start(
            requestId,
            assistantSpeakRequestSchema.parse({
              version: 1,
              requestId,
              deadline: Date.now() + SPEAK_TIMEOUT_MS,
              text: input.text,
            }),
            resolve,
            () => reject(new Error('transport')),
          )
          .catch(reject);
      });
      if (reply.type === 'error') {
        outcome = reply.code;
        fail(503, 'ASSISTANT_UNAVAILABLE', 'Listening is temporarily unavailable.');
      }
      outcome = 'done';
      return { audio: reply.audio, mime: 'audio/mpeg' };
    } catch (error) {
      if (abort.signal.aborted && outcome === 'unavailable') outcome = 'timeout';
      if (error instanceof HttpException) throw error;
      return fail(503, 'ASSISTANT_UNAVAILABLE', 'Listening is temporarily unavailable.');
    } finally {
      clearTimeout(timer);
      this.active.delete(actor.id);
      logger.info({ requestId, outcome, chars: input.text.length }, 'Nasouj speech finished');
      void transport?.close().catch(() => {});
    }
  }
}
