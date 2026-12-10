import 'reflect-metadata';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { test } from 'node:test';
import type { AssistantEvent } from '@nasj/contracts';
import type { Response } from 'express';
import { createApp } from '../src/app.js';
import { logger } from '../src/common/logging.js';
import type { Actor } from '../src/common/identity.js';
import { PrismaService } from '../src/database/prisma.service.js';
import { AssistantService } from '../src/modules/assistant/assistant.service.js';
import type { openAssistantTransport } from '../src/modules/assistant/assistant.transport.js';
import type { AccessService } from '../src/modules/foundation/access.service.js';
import { captureMail, disposableDatabase, testConfig } from './support.js';

logger.level = 'silent';

class MockOutput extends EventEmitter {
  headersSent = false;
  destroyed = false;
  writableEnded = false;
  chunks: AssistantEvent[] = [];
  status() {
    return this;
  }
  set() {
    return this;
  }
  flushHeaders() {
    this.headersSent = true;
  }
  write(line: string) {
    this.chunks.push(JSON.parse(line));
    return true;
  }
  end() {
    this.writableEnded = true;
  }
}

test('PostgreSQL persistence: two replicas enforce per-user chat limit', {
  timeout: 120_000,
}, async () => {
  const database = await disposableDatabase();
  const mail = await captureMail();
  const config = testConfig(database.url, mail.port, {
    ASSISTANT_AMQP_URL: 'amqp://unused:unused@localhost',
  });

  const app1 = await createApp({ config });
  try {
    await app1.listen(0, '127.0.0.1');
    const base1 = await app1.getUrl();
    const db1 = app1.get(PrismaService);

    const jar = new Map<string, string>();
    const call = async (
      baseUrl: string,
      path: string,
      method = 'GET',
      body?: unknown,
      extra = {},
    ) => {
      const response = await fetch(baseUrl + path, {
        method,
        headers: {
          Origin: config.PUBLIC_APP_URL,
          'Content-Type': 'application/json',
          Cookie: [...jar].map(([k, v]) => `${k}=${v}`).join('; '),
          ...extra,
        },
        body: method === 'GET' ? undefined : JSON.stringify(body ?? {}),
      });
      for (const cookie of response.headers.getSetCookie()) {
        const pair = cookie.split(';')[0];
        const at = pair.indexOf('=');
        jar.set(pair.slice(0, at), pair.slice(at + 1));
      }
      return response;
    };

    const email = 'assistant-replica-test@example.com';
    const password = 'Nasj-test-only-password-2026!';
    assert.equal(
      (
        await call(base1, '/api/auth/sign-up/email', 'POST', {
          email,
          password,
          name: 'Replica user',
        })
      ).status,
      202,
    );
    await db1.user.update({ where: { email }, data: { emailVerified: true } });
    assert.equal(
      (await call(base1, '/api/auth/sign-in/email', 'POST', { email, password })).status,
      200,
    );
    const me = (await (await call(base1, '/api/v1/me')).json()) as {
      user: { id: string };
    };

    // Two AssistantService replicas backed by two independent PrismaService pools
    const dbPoolA = new PrismaService(config);
    const dbPoolB = new PrismaService(config);
    await dbPoolA.onModuleInit();
    await dbPoolB.onModuleInit();
    try {
      const started: { id: string; emit: (e: AssistantEvent) => void }[] = [];
      const transport: typeof openAssistantTransport = async () => ({
        close: async () => {},
        start: async (id, _body, emit) => {
          started.push({ id, emit });
        },
      });
      const access = {
        context: async () => ({ personas: ['BUYER_REPRESENTATIVE'] }),
      } as unknown as AccessService;
      const replicaA = new AssistantService(config, access, dbPoolA, transport);
      const replicaB = new AssistantService(config, access, dbPoolB, transport);

      const actor: Actor = {
        id: me.user.id,
        role: 'USER',
        sessionId: 'sess-replica',
        sessionCreatedAt: new Date(),
        sessionExpiresAt: new Date(Date.now() + 3600_000),
      };
      const chat = {
        language: 'en' as const,
        messages: [{ role: 'user' as const, content: 'Hello' }],
      };

      const outA = new MockOutput();
      const streamA = replicaA.stream(actor, chat, outA as unknown as Response);
      while (started.length < 1) await new Promise((r) => setTimeout(r, 10));

      await assert.rejects(replicaB.stream(actor, chat, new MockOutput() as unknown as Response), {
        status: 429,
      });

      started[0].emit({
        version: 1,
        requestId: started[0].id,
        seq: 0,
        type: 'done',
        provider: 'fake',
      });
      await streamA;

      const outB = new MockOutput();
      const streamB = replicaB.stream(actor, chat, outB as unknown as Response);
      while (started.length < 2) await new Promise((r) => setTimeout(r, 10));
      started[1].emit({
        version: 1,
        requestId: started[1].id,
        seq: 0,
        type: 'done',
        provider: 'fake',
      });
      await streamB;
      assert.equal(outB.chunks[0]?.type, 'done');
    } finally {
      await dbPoolA.onModuleDestroy();
      await dbPoolB.onModuleDestroy();
    }
  } finally {
    await app1.close().catch(() => {});
    await mail.stop();
    await database.stop();
  }
});
