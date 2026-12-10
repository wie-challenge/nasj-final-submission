import type { PrismaService } from '../database/prisma.service.js';

/** Delete expired PostgreSQL rate-limit buckets where resetAt is in the past. */
export async function pruneExpiredRateBuckets(db: PrismaService): Promise<number> {
  return db.$executeRaw`DELETE FROM "RateBucket" WHERE "resetAt" < now()`;
}
