import assert from 'node:assert/strict';
import { execFile, spawn, type ChildProcess } from 'node:child_process';
import { once } from 'node:events';
import { randomBytes } from 'node:crypto';
import { appendFile, mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createConnection, createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { promisify } from 'node:util';
import { createApp } from '../../apps/api/src/app.js';
import { logger } from '../../apps/api/src/common/logging.js';
import { PrismaService } from '../../apps/api/src/database/prisma.service.js';
import { captureMail, disposableDatabase, testConfig } from '../../apps/api/test/support.js';
import { integer, k6Image } from '../config/environments.js';
import { thresholds } from '../config/thresholds.js';
import { presets, seed } from '../fixtures/synthetic.js';
import { verifyCheckoutRace } from '../../apps/api/test/market-checkout.scenarios.js';
import { dispatchBatch } from '../../apps/api/src/jobs/outbox.js';
import { dispatchNotifications } from '../../apps/api/src/jobs/notifications.js';
import { advancedGate } from './advanced-gate.js';
import { selectProfile } from '../profiles/index.js';
import { measureBrowser } from './browser.js';
import { collectResources } from './resources.js';

const exec = promisify(execFile);
const dataset = process.env.PERF_DATASET ?? 'small';
assert.ok(Object.hasOwn(presets, dataset), 'Unknown performance dataset');
const seedValue = process.env.PERF_SEED ?? '20261205';
const accountCount = integer(process.env.PERF_DATASET_USERS, 'PERF_DATASET_USERS', 0, 1, 200);
const profile = process.argv[2] ?? 'smoke';
const { maxVUs } = selectProfile(profile, process.env);
thresholds(process.env);
const apiOnly = process.env.PERF_API_ONLY === 'yes';
assert.ok(
  !apiOnly || process.env.PERF_BROWSER !== 'yes',
  'Browser measurements require the frontend',
);
const assistant = process.env.PERF_ASSISTANT ?? 'unconfigured';
assert.ok(['unconfigured', 'timeout'].includes(assistant), 'Unknown PERF_ASSISTANT mode');
process.env.POSTGRES_TEST_IMAGE = 'postgres:16.11-alpine';
process.env.NO_PROXY = '127.0.0.1,localhost';
process.env.no_proxy = process.env.NO_PROXY;
delete process.env.MIGRATION_DATABASE_URL;

const controller = new AbortController();
for (const signal of ['SIGINT', 'SIGTERM'] as const) {
  process.on(signal, () => controller.abort(new Error(`Interrupted by ${signal}`)));
}
const runSignal = controller.signal;
const root = resolve('.');
const outputRoot = join(root, '.local/performance');
await mkdir(outputRoot, { recursive: true });
const reports = await mkdtemp(join(outputRoot, `${profile}-`));
const scratch = await mkdtemp(join(tmpdir(), 'nasj-perf-fixture-'));
const nextDist = `.next-performance-${randomBytes(6).toString('hex')}`;
const webRoot = join(root, 'apps/web');
const docker = ['--context', 'default'];
const k6Container = `nasj-perf-k6-${randomBytes(6).toString('hex')}`;
const broker = `nasj-perf-rabbit-${randomBytes(6).toString('hex')}`;
let db: Awaited<ReturnType<typeof disposableDatabase>> | undefined;
let mail: Awaited<ReturnType<typeof captureMail>> | undefined;
let app: Awaited<ReturnType<typeof createApp>> | undefined;
let webProcess: ChildProcess | undefined;

async function webPort() {
  const socket = createServer().listen(0, '127.0.0.1');
  await once(socket, 'listening');
  const address = socket.address();
  assert.ok(address && typeof address !== 'string');
  socket.close();
  await once(socket, 'close');
  return address.port;
}

async function next(args: string[], env: NodeJS.ProcessEnv) {
  const child = spawn(process.execPath, ['node_modules/next/dist/bin/next', ...args], {
    cwd: webRoot,
    env,
    stdio: 'inherit',
  });
  await once(child, 'spawn');
  return child;
}

async function stop(child: ChildProcess) {
  if (child.exitCode !== null || child.signalCode !== null) return;
  const exited = once(child, 'exit');
  child.kill('SIGTERM');
  await Promise.race([exited, delay(2000, null, { ref: false })]);
  if (child.exitCode === null && child.signalCode === null) {
    child.kill('SIGKILL');
    await exited;
  }
}

async function startBroker() {
  const password = randomBytes(24).toString('hex');
  await exec('docker', [
    ...docker,
    'run',
    '--rm',
    '-d',
    '--name',
    broker,
    '-p',
    '127.0.0.1::5672',
    '-e',
    'RABBITMQ_DEFAULT_USER=performance',
    '-e',
    `RABBITMQ_DEFAULT_PASS=${password}`,
    '-e',
    'RABBITMQ_SERVER_ADDITIONAL_ERL_ARGS=+S 2:2',
    'rabbitmq:4.2-alpine',
  ]);
  const { stdout } = await exec('docker', [...docker, 'port', broker, '5672/tcp']);
  const port = stdout.trim().split(':').at(-1);
  for (let attempt = 0; attempt < 30; attempt++) {
    runSignal.throwIfAborted();
    try {
      const socket = createConnection({ host: '127.0.0.1', port: Number(port) });
      const probeSignal = AbortSignal.any([runSignal, AbortSignal.timeout(800)]);
      try {
        await once(socket, 'connect', { signal: probeSignal });
        socket.write('AMQP\x00\x00\x09\x01');
        await once(socket, 'data', { signal: probeSignal });
      } finally {
        socket.destroy();
      }
      return `amqp://performance:${password}@127.0.0.1:${port}`;
    } catch {
      await delay(1000, undefined, { signal: runSignal });
    }
  }
  throw new Error('Disposable broker did not become ready');
}

try {
  const advanced = !['smoke', 'load'].includes(profile);
  if (advanced) {
    const preflightPath = join(reports, 'preflight.json');
    await exec('python3', ['performance/scripts/preflight.py', preflightPath]);
    const preflight = JSON.parse(await readFile(preflightPath, 'utf8'));
    const gate = advancedGate({
      approved: process.env.PERF_APPROVE_ADVANCED === 'yes',
      qualification: preflight.qualification,
    });
    assert.ok(gate.allowed, `Advanced profile blocked: ${gate.reasons.join(' ')}`);
  }
  db = await disposableDatabase({
    queryStats: true,
    ...(advanced
      ? {
          cpus: process.env.PERF_DB_CPUS,
          memoryMb: process.env.PERF_DB_MEMORY_MB,
        }
      : {}),
  });
  mail = await captureMail();
  const port = await webPort();
  const web = `http://127.0.0.1:${port}`;
  const config = testConfig(db.url, mail.port, {
    PUBLIC_APP_URL: web,
    RATE_API_MAX: 30000,
    PAYMENTS_ENABLED: 'false',
    PAYMENT_PROVIDER: 'mock',
    REAL_PAYOUTS_ENABLED: 'false',
    ARCJET_ENABLED: 'false',
    ASSISTANT_AMQP_URL: assistant === 'timeout' ? await startBroker() : undefined,
    ASSISTANT_TIMEOUT_MS: 1000,
    NOTIFICATION_EMAIL_ENABLED: 'true',
  });
  logger.level = 'error';
  app = await createApp({ config });
  await app.listen(apiOnly ? port : 0, '127.0.0.1');
  const api = await app.getUrl();
  const client = app.get(PrismaService);
  await client.$executeRaw`CREATE EXTENSION IF NOT EXISTS pg_stat_statements`;
  const seedStart = performance.now();
  const seeded = await seed(
    client,
    api,
    web,
    mail,
    Math.max(maxVUs, accountCount, process.env.PERF_CHECKOUT_RACE === 'yes' ? 2 : 1, 4),
    dataset,
    seedValue,
    reports,
  );
  const allAccounts = seeded.accounts;
  const accounts = seeded.workloadAccounts.slice(0, maxVUs);
  assert.equal(accounts.length, maxVUs, 'Each VU receives an independently authorized buyer');
  const fixtureDurationMs = Math.round(performance.now() - seedStart);
  const [revision, branch, status, sizes] = await Promise.all([
    exec('git', ['rev-parse', 'HEAD']),
    exec('git', ['rev-parse', '--abbrev-ref', 'HEAD']),
    exec('git', ['status', '--porcelain']),
    client.$queryRaw`SELECT pg_database_size(current_database())::float8 AS database_bytes,
      coalesce(sum(pg_indexes_size(oid)), 0)::float8 AS index_bytes
      FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'm')`,
  ]);
  await writeFile(
    join(reports, 'fixture.json'),
    JSON.stringify(
      {
        commit: revision.stdout.trim(),
        branch: branch.stdout.trim(),
        dirty: Boolean(status.stdout),
        dataset,
        seed: seeded.fixture.seed,
        seedHash: seeded.fixture.seedHash,
        users: allAccounts.length,
        fixture: seeded.fixture,
        fixtureDurationMs,
        sizes,
      },
      null,
      2,
    ),
  );
  await writeFile(
    join(scratch, 'session.json'),
    JSON.stringify({
      web,
      api,
      accounts,
      actors: seeded.actors,
      resources: seeded.resources,
      assistant,
      apiOnly,
    }),
    { mode: 0o600 },
  );

  if (!apiOnly) {
    const webEnv = {
      PATH: process.env.PATH,
      NODE_ENV: 'production',
      API_INTERNAL_URL: api,
      NEXT_DIST_DIR: nextDist,
      NEXT_TELEMETRY_DISABLED: '1',
    };
    const build = await next(['build'], webEnv);
    const abortBuild = () => void stop(build);
    runSignal.addEventListener('abort', abortBuild, { once: true });
    if (runSignal.aborted) abortBuild();
    const [buildCode] = await once(build, 'exit');
    runSignal.removeEventListener('abort', abortBuild);
    assert.equal(buildCode, 0, 'Next.js build must succeed');
    webProcess = await next(['start', '--hostname', '127.0.0.1', '--port', String(port)], webEnv);
    for (let attempt = 0; ; attempt++) {
      if (webProcess.exitCode !== null || attempt === 60)
        throw new Error('Disposable frontend did not become ready');
      try {
        const ready = await fetch(`${web}/api/health/ready`, {
          signal: AbortSignal.timeout(1000),
          redirect: 'error',
        });
        if (ready.ok && (await ready.json()).status === 'ready') break;
      } catch {}
      await delay(500, undefined, { signal: runSignal });
    }
  }
  if (process.env.PERF_BROWSER === 'yes') await measureBrowser(web, accounts[0], reports);
  const containers = [db.containerName, ...(assistant === 'timeout' ? [broker] : [])];
  const sample = async () =>
    appendFile(
      join(reports, 'resources.jsonl'),
      `${JSON.stringify(await collectResources(client, containers, webProcess?.pid))}\n`,
    );
  await client.$queryRaw`SELECT pg_stat_statements_reset()::text`;
  await sample();
  const sampler = new AbortController();
  const sampling = (async () => {
    while (!sampler.signal.aborted) {
      await delay(5000, undefined, { signal: sampler.signal });
      await sample();
    }
  })().catch((error) => {
    if (!sampler.signal.aborted) console.error('Resource sampling stopped', error);
  });
  try {
    const overrides = [
      'PERF_MAX_VUS',
      'PERF_ARRIVAL_RATE',
      'PERF_APPROVE_ADVANCED',
      'PERF_P95_MS',
      'PERF_ASSISTANT_P95_MS',
      'PERF_ERROR_PERCENT',
      'PERF_JOURNEYS',
      'PERF_MARKETPLACE_SHARED_PRODUCT',
      'PERF_MARKETPLACE_SAME_BUYER',
    ].flatMap((key) => (process.env[key] ? ['-e', `${key}=${process.env[key]}`] : []));
    const timeSeries = ['stress', 'spike', 'breakpoint'].includes(profile)
      ? ['--out', 'json=/reports/k6-timeseries.json']
      : [];
    const run = spawn(
      'docker',
      [
        ...docker,
        'run',
        '--rm',
        '--name',
        k6Container,
        ...(advanced
          ? ['--cpus', process.env.PERF_K6_CPUS!, '--memory', `${process.env.PERF_K6_MEMORY_MB}m`]
          : []),
        '--network',
        'host',
        '--user',
        `${process.getuid!()}:${process.getgid!()}`,
        '-v',
        `${scratch}:/fixture:ro`,
        '-v',
        `${reports}:/reports`,
        '-v',
        `${join(root, 'performance')}:/suite:ro`,
        k6Image,
        'run',
        '--include-system-env-vars=false',
        '--quiet',
        '--address',
        '',
        '-e',
        `PERF_PROFILE=${profile}`,
        ...overrides,
        ...timeSeries,
        '/suite/suite.js',
      ],
      { stdio: 'inherit', signal: runSignal },
    );
    const [code] = await once(run, 'exit');
    assert.equal(code, 0, 'k6 thresholds or execution failed');
  } finally {
    sampler.abort();
    await sampling;
    await sample();
    const queries = await client.$queryRaw`SELECT queryid::text, calls::float8, total_exec_time,
      mean_exec_time, shared_blks_read::float8,
      COALESCE(to_jsonb(stats)->>'shared_blk_read_time', to_jsonb(stats)->>'blk_read_time')::float8 AS read_ms
      FROM pg_stat_statements AS stats WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
      ORDER BY total_exec_time DESC LIMIT 25`;
    await writeFile(join(reports, 'queries.json'), JSON.stringify(queries, null, 2));
  }
  const queueBefore = {
    outbox: await client.outboxEvent.groupBy({ by: ['status'], _count: true }),
    notifications: await client.notificationDelivery.groupBy({ by: ['status'], _count: true }),
  };
  const backgroundDrainStart = performance.now();
  let outboxProcessed = 0;
  for (let batch = 0; batch < 100; batch++) {
    const processed = await dispatchBatch(client, 50);
    outboxProcessed += processed;
    if (processed < 50) break;
    assert.ok(batch < 99, 'Synthetic outbox backlog drains within 5,000 local events');
  }
  const notificationsProcessed = await dispatchNotifications(client, config, undefined, 100);
  const outboxAfter = await client.outboxEvent.groupBy({ by: ['status'], _count: true });
  const notificationAfter = await client.notificationDelivery.groupBy({
    by: ['status'],
    _count: true,
  });
  const backgroundDrainMs = performance.now() - backgroundDrainStart;
  const checkoutOrders = await client.marketOrder.findMany({
    where: { note: 'Synthetic performance qualification checkout' },
    select: {
      id: true,
      items: { select: { id: true, productId: true } },
      events: { select: { id: true } },
    },
  });
  const checkoutNotifications = await client.marketNotification.findMany({
    where: { link: { in: checkoutOrders.map((order) => `/orders/${order.id}`) } },
    select: { id: true, link: true },
  });
  const capacitySnapshot = await client.commercialOffer.findMany({
    where: { capacityDeclarationId: { startsWith: `perf-${seeded.fixture.seedHash}-capacity-` } },
    select: { capacityDeclarationId: true, quantity: true, status: true, expiresAt: true },
  });
  const capacityTotals = new Map<string, number>();
  for (const offer of capacitySnapshot) {
    if (offer.status === 'ACCEPTED' || (offer.status === 'OFFERED' && offer.expiresAt > new Date()))
      capacityTotals.set(
        offer.capacityDeclarationId,
        (capacityTotals.get(offer.capacityDeclarationId) ?? 0) + offer.quantity,
      );
  }
  const lots = await client.materialLot.findMany({
    where: { id: { startsWith: `perf-${seeded.fixture.seedHash}-` } },
    select: {
      id: true,
      receivedMilli: true,
      availableMilli: true,
      reservedMilli: true,
      issuedMilli: true,
      consumedMilli: true,
      damagedMilli: true,
      returnedMilli: true,
      quarantineMilli: true,
    },
  });
  const duplicateCommandOutcomes = await client.$queryRaw<{ count: number }[]>`
    SELECT count(*)::int AS count FROM (
      SELECT 1 FROM "CommandOutcome"
      GROUP BY "actorId", "resourceId", operation, "keyHash"
      HAVING count(*) > 1
    ) AS duplicates`;
  const duplicateOutboxAuditLinks = await client.$queryRaw<{ count: number }[]>`
    SELECT count(*)::int AS count FROM (
      SELECT 1 FROM "OutboxEvent" GROUP BY "auditEventId" HAVING count(*) > 1
    ) AS duplicates`;
  const fixtureNotificationCount = await client.notificationDelivery.count({
    where: {
      id: seeded.resources.workloadNotificationId,
      userId: seeded.resources.workloadNotificationUserId,
    },
  });
  const invariants = {
    checkoutOrders: checkoutOrders.length,
    checkoutOrdersHaveExactlyOneLine: checkoutOrders.every((order) => order.items.length === 1),
    checkoutOrdersHaveExactlyOneEvent: checkoutOrders.every((order) => order.events.length === 1),
    checkoutCoordinatorNotificationCount: checkoutNotifications.length,
    everyCheckoutHasOneCoordinatorNotification: checkoutOrders.every(
      (order) =>
        checkoutNotifications.filter((notice) => notice.link === `/orders/${order.id}`).length ===
        1,
    ),
    checkoutProductReferencesExist: checkoutOrders.every((order) =>
      order.items.every((item) => seeded.resources.approvedProductIds.includes(item.productId)),
    ),
    capacityWithinDeclarations: [...capacityTotals.values()].every((total) => total <= 100),
    inventoryConserved: lots.every(
      (lot) =>
        lot.receivedMilli ===
        lot.availableMilli +
          lot.reservedMilli +
          lot.issuedMilli +
          lot.consumedMilli +
          lot.damagedMilli +
          lot.returnedMilli +
          lot.quarantineMilli,
    ),
    duplicateCommandOutcomes: duplicateCommandOutcomes[0]?.count ?? -1,
    duplicateOutboxAuditLinks: duplicateOutboxAuditLinks[0]?.count ?? -1,
    workloadNotificationCount: fixtureNotificationCount,
    outboxProcessed,
    notificationsProcessed,
    backgroundDrainMs,
    queueBefore,
    outboxAfter,
    notificationAfter,
  };
  assert.ok(invariants.checkoutOrdersHaveExactlyOneLine, 'Checkout orders have one line each');
  assert.ok(
    invariants.checkoutOrdersHaveExactlyOneEvent,
    'Checkout has exactly one initial event per order',
  );
  assert.ok(
    invariants.everyCheckoutHasOneCoordinatorNotification,
    'Each checkout has one coordinator notice',
  );
  assert.ok(
    invariants.checkoutProductReferencesExist,
    'Checkout lines reference approved products',
  );
  assert.ok(invariants.capacityWithinDeclarations, 'Active offers remain within declared capacity');
  assert.ok(invariants.inventoryConserved, 'Synthetic lots conserve material');
  assert.equal(invariants.duplicateCommandOutcomes, 0, 'Command idempotency outcomes are unique');
  assert.equal(invariants.duplicateOutboxAuditLinks, 0, 'Outbox audit event references are unique');
  assert.equal(invariants.workloadNotificationCount, 1, 'Synthetic notification is not duplicated');
  await writeFile(join(reports, 'invariants.json'), JSON.stringify(invariants, null, 2));
  await writeFile(
    join(reports, 'background.json'),
    JSON.stringify(
      {
        backlogBeforeDispatch: queueBefore,
        dispatchedOutboxEvents: outboxProcessed,
        processedNotifications: notificationsProcessed,
        drainMs: backgroundDrainMs,
        backlogAfterDispatch: { outbox: outboxAfter, notifications: notificationAfter },
      },
      null,
      2,
    ),
  );
  const recoveryStart = performance.now();
  const readiness = await fetch(`${web}/api/health/ready`, {
    redirect: 'error',
    signal: AbortSignal.timeout(5000),
  });
  assert.equal(readiness.status, 200, 'Readiness after load removal');
  assert.equal((await readiness.json()).status, 'ready');
  await writeFile(
    join(reports, 'recovery.json'),
    JSON.stringify(
      {
        readinessMs: performance.now() - recoveryStart,
        outbox: outboxAfter,
        notifications: notificationAfter,
      },
      null,
      2,
    ),
  );
  if (assistant === 'timeout') {
    assert.equal(
      await client.assistantActiveChat.count(),
      0,
      'Timed-out assistant requests release their slots',
    );
  }
  if (process.env.PERF_CHECKOUT_RACE === 'yes')
    await verifyCheckoutRace(client, web, allAccounts[1], reports, web, allAccounts[2]);
} finally {
  console.log(`Performance reports in ${reports}`);
  await Promise.allSettled([
    ...[k6Container, ...(assistant === 'timeout' ? [broker] : [])].map((name) =>
      exec('docker', [...docker, 'rm', '-f', '--volumes', name], { timeout: 10000 }),
    ),
    ...(webProcess ? [stop(webProcess)] : []),
  ]);
  await Promise.allSettled([app?.close(), mail?.stop()]);
  await Promise.all([
    db?.stop(),
    rm(scratch, { recursive: true, force: true }),
    rm(join(webRoot, nextDist), { recursive: true, force: true }),
  ]);
}
