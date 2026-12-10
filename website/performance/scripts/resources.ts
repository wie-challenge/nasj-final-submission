import { execFile } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import { promisify } from 'node:util';
import { cpus, freemem, loadavg, totalmem } from 'node:os';
import type { PrismaService } from '../../apps/api/src/database/prisma.service.js';

const exec = promisify(execFile);

export async function collectResources(db: PrismaService, containers: string[], webPid?: number) {
  const [containersSnapshot, restarts, database, network, disk, web] = await Promise.allSettled([
    exec(
      'docker',
      ['--context', 'default', 'stats', '--no-stream', '--format', '{{json .}}', ...containers],
      { timeout: 8000 },
    ),
    exec(
      'docker',
      ['--context', 'default', 'inspect', '--format', '{{.Name}} {{.RestartCount}}', ...containers],
      { timeout: 5000 },
    ),
    db.$queryRaw`SELECT numbackends, current_setting('max_connections')::int AS max_connections,
      xact_commit::float8, xact_rollback::float8,
      deadlocks::float8, blk_read_time, blk_write_time,
      (SELECT json_agg(activity) FROM (
        SELECT state, wait_event_type, count(*)::int,
          max(extract(epoch FROM clock_timestamp() - query_start) * 1000)::float8 AS max_active_ms
        FROM pg_stat_activity
        WHERE datname = current_database() AND pid <> pg_backend_pid() AND state = 'active'
        GROUP BY state, wait_event_type
      ) AS activity) AS active_queries
      FROM pg_stat_database WHERE datname = current_database()`,
    readFile('/proc/net/dev', 'utf8'),
    readFile('/proc/diskstats', 'utf8'),
    webPid ? exec('ps', ['-p', String(webPid), '-o', 'pcpu=,rss='], { timeout: 3000 }) : null,
  ]);
  function result<T>(sample: PromiseSettledResult<T>) {
    return sample.status === 'fulfilled' ? sample.value : null;
  }
  const memory = process.memoryUsage();
  const databaseSample = result(database);
  const connectionStats = Array.isArray(databaseSample) ? databaseSample[0] : null;
  const activeQueries = connectionStats?.active_queries;
  return {
    time: new Date().toISOString(),
    host: {
      cpus: cpus().map(({ times }) => times),
      load: loadavg(),
      totalMemory: totalmem(),
      freeMemory: freemem(),
      network: result(network),
      disk: result(disk),
    },
    api: { rssBytes: memory.rss, cpuMicroseconds: process.cpuUsage() },
    web: result(web)?.stdout.trim() ?? null,
    containers:
      result(containersSnapshot)
        ?.stdout.trim()
        .split('\n')
        .filter(Boolean)
        .map((line) => JSON.parse(line)) ?? null,
    restarts: result(restarts)?.stdout.trim().split('\n') ?? null,
    database: databaseSample,
    databaseConnectionUtilization:
      connectionStats?.max_connections > 0
        ? connectionStats.numbackends / connectionStats.max_connections
        : null,
    postgresLockWaits: Array.isArray(activeQueries)
      ? activeQueries
          .filter((row) => row.wait_event_type === 'Lock')
          .reduce((total, row) => total + Number(row.count ?? 0), 0)
      : 0,
  };
}
