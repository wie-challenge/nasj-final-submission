import { Inject, Injectable, type OnModuleDestroy } from '@nestjs/common';
import { createMcpHandler, McpServer, type McpRequestContext } from '@modelcontextprotocol/server';
import { assistantGiftIdeaSchema, type AssistantToolName } from '@nasj/contracts';
import type { Request as ExpressRequest, Response as ExpressResponse } from 'express';
import { APP_CONFIG, type AppConfig } from '../../config/env.js';
import { PrismaService } from '../../database/prisma.service.js';
import type { Actor } from '../../common/identity.js';
import { logger } from '../../common/logging.js';
import { AccessService } from '../foundation/access.service.js';
import { requireMfa } from '../foundation/mfa.js';
import { MarketService } from '../market/market.service.js';
import { AssistantUploadService } from './assistant-upload.service.js';
import { runTool, toolDescriptions, toolInputs, toolsFor } from './assistant-tools.js';
import { verifyToolToken, type ToolGrant } from './tool-token.js';

// At most this many MCP requests (list + calls) per chat request, whatever the worker does.
export const MAX_MCP_CALLS_PER_REQUEST = 10;

type Caller = {
  actor: Actor;
  personas: string[];
  tools: AssistantToolName[];
  files: string[];
  requestId: string;
};

@Injectable()
export class AssistantMcpService implements OnModuleDestroy {
  private readonly used = new Map<string, { count: number; expiresAt: number }>();
  // Chat requests that already saved a gift idea image: one image per message.
  private readonly drawn = new Map<string, number>();
  private readonly handler = createMcpHandler((ctx) => this.server(ctx), {
    maxRequestBodySize: 32 * 1024,
    onerror: () => {}, // Never log request bodies or tool arguments.
  });

  constructor(
    @Inject(APP_CONFIG) private readonly config: AppConfig,
    @Inject(PrismaService) private readonly db: PrismaService,
    @Inject(AccessService) private readonly access: AccessService,
    @Inject(MarketService) private readonly market: MarketService,
    @Inject(AssistantUploadService) private readonly uploads: AssistantUploadService,
  ) {}

  async onModuleDestroy() {
    await this.handler.close();
  }

  // One fresh MCP server per HTTP request, exposing only this caller's tools.
  private server(ctx: McpRequestContext) {
    const caller = ctx.authInfo?.extra?.caller as Caller | undefined;
    const server = new McpServer({ name: 'nasj-nasouj-tools', version: '1.0.0' });
    for (const name of caller?.tools ?? []) {
      server.registerTool(
        name,
        {
          description: toolDescriptions[name],
          inputSchema: toolInputs[name],
          annotations: { readOnlyHint: true, openWorldHint: false },
        },
        async (input: unknown) => {
          const outcome = await runTool(this.market, caller!.actor, name, input, caller!.personas);
          logger.info(
            { requestId: caller!.requestId, tool: name, outcome: outcome.ok ? 'ok' : outcome.code },
            'Nasouj tool call',
          );
          // A proposal's action rides along for the worker, which turns it into an `action`
          // event and never shows it to the model.
          const body = !outcome.ok
            ? { error: outcome.code }
            : outcome.action
              ? { ...(outcome.data as object), action: outcome.action }
              : outcome.data;
          return {
            content: [{ type: 'text' as const, text: JSON.stringify(body) }],
            ...(outcome.ok ? {} : { isError: true }),
          };
        },
      );
    }
    return server;
  }

  /** Returns the caller, or an HTTP status to answer with. */
  async authorize(authorization: string | undefined): Promise<Caller | 401 | 403 | 429> {
    const secret = this.config.ASSISTANT_TOOL_TOKEN_SECRET;
    const token = /^Bearer ([A-Za-z0-9._-]{20,2048})$/.exec(authorization ?? '')?.[1];
    if (!this.config.ASSISTANT_TOOLS_ENABLED || !secret || !token) return 401;
    const grant = await verifyToolToken(secret, token);
    if (!grant) return 401;
    if (!this.spend(grant)) return 429;
    // The chat may outlive a sign-out: check the session and account again on every call.
    const [session, user] = await Promise.all([
      this.db.session.findUnique({
        where: { id: grant.sessionId },
        select: { userId: true, createdAt: true, expiresAt: true },
      }),
      this.db.user.findUnique({
        where: { id: grant.userId },
        select: { status: true, emailVerified: true, role: true },
      }),
    ]);
    if (!session || session.userId !== grant.userId || session.expiresAt <= new Date()) return 401;
    if (user?.status !== 'ACTIVE' || !user.emailVerified) return 403;
    const actor: Actor = {
      id: grant.userId,
      requestId: grant.requestId,
      role: user.role,
      sessionId: grant.sessionId,
      sessionCreatedAt: session.createdAt,
      sessionExpiresAt: session.expiresAt,
    };
    try {
      await requireMfa(this.db, actor, this.config.REQUIRE_PRIVILEGED_MFA);
    } catch {
      return 403;
    }
    const { personas } = await this.access.context(actor);
    const allowed = new Set(toolsFor(personas, this.config.ASSISTANT_AGENT_ENABLED));
    return {
      actor,
      personas,
      requestId: grant.requestId,
      tools: grant.tools.filter((t) => allowed.has(t)),
      files: grant.files,
    };
  }

  private spend(grant: ToolGrant) {
    const now = Date.now() / 1000;
    for (const [id, entry] of this.used) if (entry.expiresAt < now) this.used.delete(id);
    const entry = this.used.get(grant.requestId) ?? { count: 0, expiresAt: grant.expiresAt };
    entry.count += 1;
    this.used.set(grant.requestId, entry);
    return entry.count <= MAX_MCP_CALLS_PER_REQUEST;
  }

  /** A file attached to this chat message, for the worker to read. Same token as the tools. */
  async download(req: ExpressRequest, res: ExpressResponse, id: string) {
    const caller = await this.authorize(req.headers.authorization);
    if (typeof caller === 'number') {
      res.status(caller).json({ code: caller === 429 ? 'TOO_MANY_CALLS' : 'UNAUTHORIZED' });
      return;
    }
    const file = caller.files.includes(id) ? await this.uploads.read(caller.actor.id, id) : null;
    logger.info(
      { requestId: caller.requestId, outcome: file ? 'ok' : 'NOT_FOUND' },
      'Nasouj file read',
    );
    if (!file) {
      res.status(404).json({ code: 'NOT_FOUND' });
      return;
    }
    res
      .status(200)
      .set({
        'Content-Type': file.mime,
        'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff',
        'Content-Disposition': 'attachment',
      })
      .send(Buffer.from(file.bytes));
  }

  /** Saves a gift idea image the worker drew (draw_gift_idea) as one of the user's uploads. */
  async saveGiftIdea(req: ExpressRequest, res: ExpressResponse) {
    const caller = await this.authorize(req.headers.authorization);
    if (typeof caller === 'number') {
      res.status(caller).json({ code: caller === 429 ? 'TOO_MANY_CALLS' : 'UNAUTHORIZED' });
      return;
    }
    const parsed = assistantGiftIdeaSchema.safeParse(req.body);
    let outcome: 'ok' | 'FORBIDDEN' | 'INVALID_INPUT' | 'ONE_PER_MESSAGE' | 'DAILY_LIMIT';
    let saved: { id: string } | null = null;
    const now = Date.now();
    for (const [id, expiresAt] of this.drawn) if (expiresAt < now) this.drawn.delete(id);
    if (!caller.tools.includes('draw_gift_idea')) outcome = 'FORBIDDEN';
    else if (!parsed.success) outcome = 'INVALID_INPUT';
    else if (this.drawn.has(caller.requestId)) outcome = 'ONE_PER_MESSAGE';
    else {
      this.drawn.set(caller.requestId, now + 120_000);
      try {
        saved = await this.uploads.saveGiftIdea(
          caller.actor.id,
          Buffer.from(parsed.data.base64, 'base64'),
        );
        outcome = saved ? 'ok' : 'DAILY_LIMIT';
      } catch {
        outcome = 'INVALID_INPUT';
      }
    }
    logger.info({ requestId: caller.requestId, outcome }, 'Nasouj gift idea');
    if (saved) {
      res.status(201).json(saved);
      return;
    }
    const status = { FORBIDDEN: 403, INVALID_INPUT: 400, ONE_PER_MESSAGE: 429, DAILY_LIMIT: 429 }[
      outcome as Exclude<typeof outcome, 'ok'>
    ];
    res.status(status).json({ code: outcome });
  }

  async handle(req: ExpressRequest, res: ExpressResponse) {
    if (req.method !== 'POST') {
      res.status(405).set('Allow', 'POST').json({ code: 'METHOD_NOT_ALLOWED' });
      return;
    }
    const caller = await this.authorize(req.headers.authorization);
    if (typeof caller === 'number') {
      res.status(caller).json({ code: caller === 429 ? 'TOO_MANY_CALLS' : 'UNAUTHORIZED' });
      return;
    }
    const headers = new Headers();
    for (const [name, value] of Object.entries(req.headers))
      if (typeof value === 'string' && name !== 'authorization') headers.set(name, value);
    const request = new Request(`http://internal${req.originalUrl}`, {
      method: 'POST',
      headers,
      body: JSON.stringify(req.body ?? null),
    });
    const response = await this.handler.fetch(request, {
      parsedBody: req.body,
      authInfo: {
        token: 'verified',
        clientId: 'nasouj-worker',
        scopes: caller.tools,
        extra: { caller },
      },
    });
    res.status(response.status);
    for (const [name, value] of response.headers) res.setHeader(name, value);
    // nosemgrep: javascript.express.security.audit.xss.direct-response-write.direct-response-write -- MCP returns structured JSON/text, never HTML.
    res.send(Buffer.from(await response.arrayBuffer()));
  }
}
