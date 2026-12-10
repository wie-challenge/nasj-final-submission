import { createHash } from 'node:crypto';
import { Inject, Injectable } from '@nestjs/common';
import {
  ASSISTANT_GIFT_IDEA_FILENAME,
  ASSISTANT_MAX_GIFT_IDEA_BYTES,
  ASSISTANT_MAX_GIFT_IDEAS_PER_DAY,
  ASSISTANT_MAX_UPLOAD_BYTES,
  type AssistantUploadInput,
  type AssistantUploadView,
} from '@nasj/contracts';
import { APP_CONFIG, type AppConfig } from '../../config/env.js';
import { fail } from '../../common/errors.js';
import type { Actor } from '../../common/identity.js';
import { PrismaService } from '../../database/prisma.service.js';

// Files attached to Nasouj chats. They belong to the user (not an organization), live 24 hours,
// and are only read back by the worker through /internal/files/:id with that chat's token.
export const UPLOAD_HOURS = 24;
export const MAX_UPLOADS_PER_HOUR = 20;

// The declared type must match the file's first bytes (never trust the name or the browser).
const signatures: Record<AssistantUploadInput['mime'], (b: Buffer) => boolean> = {
  'image/png': (b) => b.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10])),
  'image/jpeg': (b) => b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff,
  'image/webp': (b) =>
    b.subarray(0, 4).toString('latin1') === 'RIFF' &&
    b.subarray(8, 12).toString('latin1') === 'WEBP',
  'application/pdf': (b) => b.subarray(0, 5).toString('latin1') === '%PDF-',
};
export const kindOf = (mime: string): AssistantUploadView['kind'] =>
  mime === 'application/pdf' ? 'pdf' : 'image';

@Injectable()
export class AssistantUploadService {
  constructor(
    @Inject(APP_CONFIG) private readonly config: AppConfig,
    @Inject(PrismaService) private readonly db: PrismaService,
  ) {}

  // Files are read by the worker through the tool token, so they need tools switched on.
  private requireEnabled() {
    if (!this.config.ASSISTANT_LIVE_ENABLED || !this.config.ASSISTANT_TOOLS_ENABLED)
      fail(503, 'ASSISTANT_FILES_OFF', 'Nasouj cannot read files right now.');
  }

  async upload(actor: Actor, input: AssistantUploadInput): Promise<AssistantUploadView> {
    this.requireEnabled();
    const bytes = Buffer.from(input.base64, 'base64');
    if (!bytes.length) fail(400, 'FILE_EMPTY', 'This file is empty.');
    if (bytes.length > ASSISTANT_MAX_UPLOAD_BYTES)
      fail(413, 'FILE_TOO_LARGE', 'Choose a file no larger than 4 MB.');
    if (!signatures[input.mime](bytes))
      fail(400, 'FILE_TYPE_REJECTED', 'Attach a PNG, JPEG or WebP photo, or a PDF.');
    const now = new Date();
    await this.db.assistantUpload.deleteMany({ where: { expiresAt: { lte: now } } });
    const recent = await this.db.assistantUpload.count({
      where: { userId: actor.id, createdAt: { gt: new Date(now.getTime() - 3600_000) } },
    });
    if (recent >= MAX_UPLOADS_PER_HOUR)
      fail(429, 'UPLOAD_LIMIT', 'Too many files for now. Try again in an hour.');
    const row = await this.db.assistantUpload.create({
      data: {
        userId: actor.id,
        filename: input.filename,
        mime: input.mime,
        bytes,
        sha256: createHash('sha256').update(bytes).digest('hex'),
        createdAt: now,
        expiresAt: new Date(now.getTime() + UPLOAD_HOURS * 3600_000),
      },
      select: { id: true, filename: true, mime: true },
    });
    return { id: row.id, filename: row.filename, kind: kindOf(row.mime) };
  }

  /** The attachments of one chat message, only if all are this user's and not expired. */
  async resolve(actor: Actor, ids: string[]) {
    if (!ids.length) return [];
    this.requireEnabled();
    const rows = await this.db.assistantUpload.findMany({
      where: { id: { in: ids }, userId: actor.id, expiresAt: { gt: new Date() } },
      select: { id: true, filename: true, mime: true },
    });
    if (rows.length !== new Set(ids).size)
      fail(400, 'ATTACHMENT_NOT_FOUND', 'This file is no longer available. Attach it again.');
    return rows.map((r) => ({ id: r.id, kind: kindOf(r.mime), name: r.filename }));
  }

  /**
   * A gift idea image the worker drew for this user (draw_gift_idea). Kept like an upload
   * (24 hours, owner only), so the widget can show it and the custom order form can use it.
   * Returns null when the user already has the day's maximum.
   */
  async saveGiftIdea(userId: string, bytes: Buffer<ArrayBuffer>): Promise<{ id: string } | null> {
    if (
      !bytes.length ||
      bytes.length > ASSISTANT_MAX_GIFT_IDEA_BYTES ||
      !signatures['image/jpeg'](bytes)
    )
      fail(400, 'FILE_TYPE_REJECTED', 'Not a JPEG image.');
    const now = new Date();
    // Uploads live 24 hours, so the rows still there are exactly the last day's ideas.
    const today = await this.db.assistantUpload.count({
      where: {
        userId,
        filename: ASSISTANT_GIFT_IDEA_FILENAME,
        createdAt: { gt: new Date(now.getTime() - 24 * 3600_000) },
      },
    });
    if (today >= ASSISTANT_MAX_GIFT_IDEAS_PER_DAY) return null;
    const row = await this.db.assistantUpload.create({
      data: {
        userId,
        filename: ASSISTANT_GIFT_IDEA_FILENAME,
        mime: 'image/jpeg',
        bytes,
        sha256: createHash('sha256').update(bytes).digest('hex'),
        createdAt: now,
        expiresAt: new Date(now.getTime() + UPLOAD_HOURS * 3600_000),
      },
      select: { id: true },
    });
    return row;
  }

  /** One of the user's own unexpired images, for the widget and the custom order form. */
  async ownImage(actor: Actor, id: string) {
    const file = /^[a-z0-9]{20,40}$/.test(id)
      ? await this.db.assistantUpload.findFirst({
          where: { id, userId: actor.id, expiresAt: { gt: new Date() } },
          select: { mime: true, bytes: true },
        })
      : null;
    if (!file || kindOf(file.mime) !== 'image')
      fail(404, 'ATTACHMENT_NOT_FOUND', 'This image is no longer available.');
    return file;
  }

  /** Bytes for the worker; the caller has already checked the token lists this file. */
  async read(userId: string, id: string) {
    return this.db.assistantUpload.findFirst({
      where: { id, userId, expiresAt: { gt: new Date() } },
      select: { mime: true, bytes: true },
    });
  }
}
