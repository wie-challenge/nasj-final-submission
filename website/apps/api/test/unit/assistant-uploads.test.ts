import 'reflect-metadata';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { HttpException } from '@nestjs/common';
import type { Response } from 'express';
import {
  ASSISTANT_GIFT_IDEA_FILENAME,
  ASSISTANT_MAX_GIFT_IDEAS_PER_DAY,
  assistantChatSchema,
  assistantUploadSchema,
} from '@nasj/contracts';
import {
  AssistantUploadService,
  MAX_UPLOADS_PER_HOUR,
} from '../../src/modules/assistant/assistant-upload.service.js';
import { AssistantService } from '../../src/modules/assistant/assistant.service.js';
import type { openAssistantTransport } from '../../src/modules/assistant/assistant.transport.js';
import type { AccessService } from '../../src/modules/foundation/access.service.js';
import type { PrismaService } from '../../src/database/prisma.service.js';
import type { Actor } from '../../src/common/identity.js';
import { validateEnvironment } from '../../src/config/env.js';

const config = (extra = {}) =>
  validateEnvironment({
    PUBLIC_APP_URL: 'http://localhost:3000',
    DATABASE_URL: 'postgresql://unused:unused@localhost/test',
    BETTER_AUTH_SECRET: 'a'.repeat(64),
    ASSISTANT_LIVE_ENABLED: 'true',
    ASSISTANT_AMQP_URL: 'amqp://unused:unused@localhost',
    ASSISTANT_TOOLS_ENABLED: 'true',
    ASSISTANT_TOOL_TOKEN_SECRET: 't'.repeat(64),
    ...extra,
  });
const actor: Actor = {
  id: 'user-1',
  role: 'USER',
  sessionId: 'session-1',
  sessionCreatedAt: new Date(),
  sessionExpiresAt: new Date(Date.now() + 3600000),
};

type Row = {
  id: string;
  userId: string;
  filename: string;
  mime: string;
  bytes: Buffer;
  sha256: string;
  createdAt: Date;
  expiresAt: Date;
};
// Just enough of Prisma for the upload service, with the same filters it sends.
function fakeDb(rows: Row[] = []) {
  let n = 0;
  const live = (r: Row, where: { userId?: string; expiresAt?: { gt: Date } }) =>
    (!where.userId || r.userId === where.userId) &&
    (!where.expiresAt || r.expiresAt > where.expiresAt.gt);
  const db = {
    $transaction: async (operation: (tx: unknown) => Promise<unknown>) =>
      operation({
        $executeRaw: async () => 0,
        $queryRaw: async () => [{ requestId: 'reserved' }],
      }),
    $executeRaw: async () => 0,
    assistantUpload: {
      deleteMany: async ({ where }: { where: { expiresAt: { lte: Date } } }) => {
        const before = rows.length;
        rows.splice(0, rows.length, ...rows.filter((r) => r.expiresAt > where.expiresAt.lte));
        return { count: before - rows.length };
      },
      count: async ({
        where,
      }: {
        where: { userId: string; filename?: string; createdAt: { gt: Date } };
      }) =>
        rows.filter(
          (r) =>
            r.userId === where.userId &&
            (!where.filename || r.filename === where.filename) &&
            r.createdAt > where.createdAt.gt,
        ).length,
      create: async ({ data }: { data: Omit<Row, 'id'> }) => {
        const row = { id: `cmupload${String(++n).padStart(17, '0')}`, ...data };
        rows.push(row);
        return row;
      },
      findMany: async ({
        where,
      }: {
        where: { id: { in: string[] }; userId: string; expiresAt: { gt: Date } };
      }) => rows.filter((r) => where.id.in.includes(r.id) && live(r, where)),
      findFirst: async ({
        where,
      }: {
        where: { id: string; userId: string; expiresAt: { gt: Date } };
      }) => rows.find((r) => r.id === where.id && live(r, where)) ?? null,
    },
  };
  return { db: db as unknown as PrismaService, rows };
}

const PNG = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13]);
const PDF = Buffer.from('%PDF-1.7\n1 0 obj\n');
const input = (mime: string, bytes: Buffer, filename = 'invoice.png') =>
  assistantUploadSchema.parse({ filename, mime, base64: bytes.toString('base64') });
const status = async (promise: Promise<unknown>) => {
  try {
    await promise;
    return 0;
  } catch (error) {
    assert.ok(error instanceof HttpException);
    return error.getStatus();
  }
};

test('uploads keep the bytes for 24 hours and check them against the declared type', async () => {
  const { db, rows } = fakeDb();
  const uploads = new AssistantUploadService(config(), db);
  const png = await uploads.upload(actor, input('image/png', PNG));
  assert.deepEqual({ ...png, id: '' }, { id: '', filename: 'invoice.png', kind: 'image' });
  const pdf = await uploads.upload(actor, input('application/pdf', PDF, 'facture.pdf'));
  assert.equal(pdf.kind, 'pdf');
  assert.equal(rows[0]?.sha256.length, 64);
  const hours = (rows[0]!.expiresAt.getTime() - rows[0]!.createdAt.getTime()) / 3600000;
  assert.equal(hours, 24);
  // A PDF renamed .png, or HTML sent as a PDF, is refused.
  assert.equal(await status(uploads.upload(actor, input('image/png', PDF))), 400);
  assert.equal(
    await status(uploads.upload(actor, input('application/pdf', Buffer.from('<html>')))),
    400,
  );
});

test('the contract refuses other types, bad names and oversized files', () => {
  const ok = { filename: 'a.png', mime: 'image/png', base64: PNG.toString('base64') };
  assert.equal(assistantUploadSchema.safeParse(ok).success, true);
  assert.equal(assistantUploadSchema.safeParse({ ...ok, mime: 'image/svg+xml' }).success, false);
  assert.equal(assistantUploadSchema.safeParse({ ...ok, filename: '' }).success, false);
  assert.equal(
    assistantUploadSchema.safeParse({ ...ok, base64: 'A'.repeat(6 * 1024 * 1024) }).success,
    false,
  );
  const chat = { language: 'en', messages: [{ role: 'user', content: 'Read this' }] };
  const ids = (n: number) =>
    Array.from({ length: n }, (_, i) => ({ id: `cmfile${i}`.padEnd(25, '0') }));
  assert.equal(assistantChatSchema.safeParse({ ...chat, attachments: ids(3) }).success, true);
  assert.equal(assistantChatSchema.safeParse({ ...chat, attachments: ids(4) }).success, false);
  assert.equal(
    assistantChatSchema.safeParse({ ...chat, attachments: [{ id: '../secret' }] }).success,
    false,
  );
});

test('uploads are limited per hour and switched off with the tools', async () => {
  const { db, rows } = fakeDb();
  const uploads = new AssistantUploadService(config(), db);
  for (let i = 0; i < MAX_UPLOADS_PER_HOUR; i++)
    await uploads.upload(actor, input('image/png', PNG));
  assert.equal(await status(uploads.upload(actor, input('image/png', PNG))), 429);
  assert.equal(rows.length, MAX_UPLOADS_PER_HOUR);
  const off = new AssistantUploadService(config({ ASSISTANT_TOOLS_ENABLED: 'false' }), db);
  assert.equal(await status(off.upload(actor, input('image/png', PNG))), 503);
});

test('expired files are deleted on the next upload and cannot be attached', async () => {
  const old = new Date(Date.now() - 25 * 3600000);
  const { db, rows } = fakeDb([
    {
      id: 'cmexpired0000000000000001',
      userId: 'user-1',
      filename: 'old.png',
      mime: 'image/png',
      bytes: PNG,
      sha256: '0'.repeat(64),
      createdAt: old,
      expiresAt: new Date(old.getTime() + 24 * 3600000),
    },
  ]);
  const uploads = new AssistantUploadService(config(), db);
  assert.equal(await status(uploads.resolve(actor, ['cmexpired0000000000000001'])), 400);
  await uploads.upload(actor, input('image/png', PNG));
  assert.equal(
    rows.some((r) => r.id === 'cmexpired0000000000000001'),
    false,
  );
});

test("a chat can attach only the user's own files, checked before the stream starts", async () => {
  const { db } = fakeDb();
  const uploads = new AssistantUploadService(config(), db);
  const mine = await uploads.upload(actor, input('application/pdf', PDF, 'facture.pdf'));
  let seen: unknown;
  const transport: typeof openAssistantTransport = async () => ({
    close: async () => {},
    start: async (id, body, emit) => {
      seen = body;
      emit({ version: 1, requestId: id, seq: 0, type: 'delta', text: 'Total 667.400 TND.' });
      emit({ version: 1, requestId: id, seq: 1, type: 'done', provider: 'primary' });
    },
  });
  const access = {
    context: async () => ({ personas: ['BUYER_REPRESENTATIVE'] }),
  } as unknown as AccessService;
  const service = new AssistantService(config(), access, db, transport, uploads);
  const res = {
    headersSent: false,
    destroyed: false,
    writableEnded: false,
    once() {},
    removeListener() {},
    status() {
      return this;
    },
    set() {
      return this;
    },
    flushHeaders() {
      this.headersSent = true;
    },
    write: () => true,
    end() {
      this.writableEnded = true;
    },
  };
  const chat = (id: string) => ({
    language: 'en' as const,
    messages: [{ role: 'user' as const, content: 'Is this invoice right?' }],
    attachments: [{ id }],
  });
  await service.stream(actor, chat(mine.id), res as unknown as Response);
  assert.deepEqual((seen as { attachments: unknown }).attachments, [
    { id: mine.id, kind: 'pdf', name: 'facture.pdf' },
  ]);
  const stranger = { ...actor, id: 'user-2' };
  seen = undefined;
  assert.equal(
    await status(service.stream(stranger, chat(mine.id), { ...res } as unknown as Response)),
    400,
  );
  assert.equal(seen, undefined, 'nothing reaches the worker');
});

const JPEG = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0, 16, 74, 70, 73, 70]);

test('gift ideas are JPEGs kept like uploads, at most five a day per user', async () => {
  const { db, rows } = fakeDb();
  const uploads = new AssistantUploadService(config(), db);
  // Uploads with other names do not count towards the gift idea cap.
  await uploads.upload(actor, input('image/png', PNG));
  for (let i = 0; i < ASSISTANT_MAX_GIFT_IDEAS_PER_DAY; i++)
    assert.ok(await uploads.saveGiftIdea(actor.id, JPEG));
  assert.equal(await uploads.saveGiftIdea(actor.id, JPEG), null);
  // Someone else still can.
  assert.ok(await uploads.saveGiftIdea('user-2', JPEG));
  const idea = rows.find((r) => r.filename === ASSISTANT_GIFT_IDEA_FILENAME)!;
  assert.equal(idea.mime, 'image/jpeg');
  assert.equal((idea.expiresAt.getTime() - idea.createdAt.getTime()) / 3600000, 24);
  assert.equal(await status(uploads.saveGiftIdea('user-3', PNG)), 400);
});

test('the owner can load their own images, nobody else and never a PDF', async () => {
  const { db } = fakeDb();
  const uploads = new AssistantUploadService(config(), db);
  const idea = (await uploads.saveGiftIdea(actor.id, JPEG))!;
  const pdf = await uploads.upload(actor, input('application/pdf', PDF, 'facture.pdf'));
  assert.equal((await uploads.ownImage(actor, idea.id)).mime, 'image/jpeg');
  assert.equal(await status(uploads.ownImage({ ...actor, id: 'user-2' }, idea.id)), 404);
  assert.equal(await status(uploads.ownImage(actor, pdf.id)), 404);
  assert.equal(await status(uploads.ownImage(actor, '../etc/passwd')), 404);
});
