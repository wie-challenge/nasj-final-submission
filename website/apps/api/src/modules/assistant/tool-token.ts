import { SignJWT, jwtVerify } from 'jose';
import { assistantToolNames, type AssistantToolName } from '@nasj/contracts';

// The token lets the Nasouj worker call read tools as the signed-in user, for one chat
// request only. NestJS both signs and verifies it, so a server-only HMAC secret is enough;
// the worker just passes it back. It never reaches the browser.
const ISSUER = 'nasj-api';
const AUDIENCE = 'nasouj-mcp';
export const TOOL_TOKEN_SECONDS = 90;

export type ToolGrant = {
  userId: string;
  sessionId: string;
  requestId: string;
  tools: AssistantToolName[];
  files: string[]; // assistant upload ids attached to this chat message
  expiresAt: number; // epoch seconds
};
const FILE_ID = /^[a-z0-9]{20,40}$/;

const key = (secret: string) => new TextEncoder().encode(secret);

export async function mintToolToken(
  secret: string,
  grant: Omit<ToolGrant, 'expiresAt'>,
): Promise<string> {
  return new SignJWT({ sid: grant.sessionId, tools: grant.tools, files: grant.files })
    .setProtectedHeader({ alg: 'HS256', typ: 'JWT' })
    .setIssuer(ISSUER)
    .setAudience(AUDIENCE)
    .setSubject(grant.userId)
    .setJti(grant.requestId)
    .setIssuedAt()
    .setExpirationTime(`${TOOL_TOKEN_SECONDS}s`)
    .sign(key(secret));
}

const known = new Set<string>(assistantToolNames);

export async function verifyToolToken(secret: string, token: string): Promise<ToolGrant | null> {
  try {
    const { payload } = await jwtVerify(token, key(secret), {
      algorithms: ['HS256'],
      issuer: ISSUER,
      audience: AUDIENCE,
      requiredClaims: ['sub', 'jti', 'exp', 'iat'],
      maxTokenAge: `${TOOL_TOKEN_SECONDS}s`,
    });
    const { sub, jti, exp, sid, tools, files = [] } = payload;
    if (
      !Array.isArray(files) ||
      files.length > 3 ||
      !files.every((id): id is string => typeof id === 'string' && FILE_ID.test(id)) ||
      typeof sub !== 'string' ||
      typeof jti !== 'string' ||
      typeof exp !== 'number' ||
      typeof sid !== 'string' ||
      !Array.isArray(tools) ||
      !tools.every((name): name is AssistantToolName => typeof name === 'string' && known.has(name))
    )
      return null;
    return { userId: sub, sessionId: sid, requestId: jti, tools, files, expiresAt: exp };
  } catch {
    return null;
  }
}
