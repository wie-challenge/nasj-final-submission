import { connect } from 'amqplib';
import type { z } from 'zod';
import { assistantEventSchema, type AssistantEvent } from '@nasj/contracts';

export const ASSISTANT_QUEUE = 'nasouj.chat.v1';
export const TRANSCRIBE_QUEUE = 'nasouj.transcribe.v1';
export const SPEAK_QUEUE = 'nasouj.speak.v1';
export const queueOptions = {
  durable: false,
  arguments: { 'x-message-ttl': 60000, 'x-max-length': 100, 'x-overflow': 'reject-publish' },
};

export function decodeReply<E extends { requestId: string }>(
  schema: z.ZodType<E>,
  body: Buffer,
  correlationId: unknown,
  requestId: string,
  maxBytes = 20000,
): E | null {
  if (correlationId !== requestId) return null;
  if (body.length > maxBytes) throw new Error('Oversized event');
  const event = schema.parse(JSON.parse(body.toString('utf8')));
  return event.requestId === requestId ? event : null;
}
export const decodeAssistantEvent = (body: Buffer, correlationId: unknown, requestId: string) =>
  decodeReply(assistantEventSchema, body, correlationId, requestId);

/** Which queue a request goes to, what its replies look like, and their size limit. */
export type Route<E> = { queue: string; schema: z.ZodType<E>; maxBytes?: number };
const chatRoute: Route<AssistantEvent> = { queue: ASSISTANT_QUEUE, schema: assistantEventSchema };

/** Whether a worker is listening on the chat queue right now. Never throws. */
export async function assistantOnline(url: string): Promise<boolean> {
  try {
    const connection = await connect(url, { timeout: 3000 });
    connection.on('error', () => {}); // Never log broker URLs/credentials.
    try {
      const channel = await connection.createChannel();
      channel.on('error', () => {});
      const queue = await channel.assertQueue(ASSISTANT_QUEUE, queueOptions);
      return queue.consumerCount > 0;
    } finally {
      await connection.close().catch(() => {});
    }
  } catch {
    return false;
  }
}

// A reply queue belongs to one HTTP request. No browser-supplied routing or identity is accepted.
/** The chat stream (queue nasouj.chat.v1). */
export const openAssistantTransport = (url: string, signal: AbortSignal) =>
  openBrokerTransport(url, signal, chatRoute);

export async function openBrokerTransport<E extends { requestId: string }>(
  url: string,
  signal: AbortSignal,
  route: Route<E>,
) {
  const connection = await connect(url, { timeout: 5000 });
  connection.on('error', () => {}); // Never log broker URLs/credentials.
  let closed = false;
  const close = async () => {
    if (closed) return;
    closed = true;
    signal.removeEventListener('abort', aborted);
    await connection.close().catch(() => {});
  };
  const aborted = () => {
    void close();
  };
  signal.addEventListener('abort', aborted, { once: true });
  try {
    signal.throwIfAborted();
    const channel = await connection.createConfirmChannel();
    channel.on('error', () => {});
    const requestQueue = await channel.assertQueue(route.queue, queueOptions);
    if (requestQueue.consumerCount === 0) throw new Error('No assistant consumer');
    const reply = await channel.assertQueue('', {
      exclusive: true,
      autoDelete: true,
      durable: false,
    });
    return {
      close,
      async start(
        requestId: string,
        body: { deadline: number },
        event: (event: E) => void,
        failed: () => void,
      ) {
        connection.once('close', () => {
          if (!closed) failed();
        });
        channel.once('close', () => {
          if (!closed) failed();
        });
        await channel.consume(
          reply.queue,
          (message) => {
            if (!message) {
              failed();
              return;
            }
            try {
              const parsed = decodeReply(
                route.schema,
                message.content,
                message.properties.correlationId,
                requestId,
                route.maxBytes,
              );
              if (parsed) event(parsed);
            } catch {
              failed();
            }
          },
          { noAck: true },
        );
        signal.throwIfAborted();
        const remaining = body.deadline - Date.now();
        if (remaining <= 0) throw new Error('Assistant request expired');
        channel.sendToQueue(route.queue, Buffer.from(JSON.stringify(body)), {
          correlationId: requestId,
          replyTo: reply.queue,
          contentType: 'application/json',
          expiration: String(remaining),
          persistent: false,
        });
        await channel.waitForConfirms();
      },
    };
  } catch (error) {
    await close();
    throw error;
  }
}
