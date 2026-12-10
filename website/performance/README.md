# NASJ performance and reliability

The lab runs k6 against a newly migrated disposable PostgreSQL 16.11 container, a loopback NestJS API, and a loopback Next.js production build. Playwright and the RabbitMQ timeout case are optional. The existing production deployment has a separate public probe.

## Architecture audit

- **Website.** Next.js rewrites `/api/*` to the NestJS/Express API. Better Auth handles email verification and cookie sessions. Writes require the configured origin and JSON content, and protected domain mutations validate the CSRF token. The API uses PostgreSQL via Prisma's pg adapter, with a five-second connection timeout and the driver's default pool size. Arcjet complements the database-backed rate limiter. Most API responses default to `no-store`. The separate jobs process drains the database-backed outbox, notification and webhook work. The lab uses the existing disposable PostgreSQL and SMTP helpers. [API bootstrap](../apps/api/src/app.ts) · [Database adapter](../apps/api/src/database/prisma.service.ts) · [Jobs](../docs/07-operations/background-jobs.md)
- **Deployment.** Production CI builds and attests an exact release, tests its native artifact with PostgreSQL 16, then deploys over pinned SSH. The FelCloud configuration uses systemd and adopts the existing Nginx config with `nginx -t`. Local Compose defines PostgreSQL and Mailpit services without CPU or memory limits. The live proxy directives, running service limits, VPS capacity, and current timer status require host access and were outside this audit. [Deployment workflow](../.github/workflows/ci.yml) · [Nginx role](../infrastructure/ansible/roles/nginx/tasks/main.yml) · [Compose](../docker-compose.yml)
- **Nasouj.** The protected endpoint streams NDJSON through RabbitMQ to the sibling Python worker, whose providers include fake replies and Ollama. The API bounds each user's active chat count, total chats, reply size, and reply time. The queue bounds message length and TTL. The lab exercises an unconfigured broker or a real disposable broker with no reply consumer. [Assistant API](../apps/api/src/modules/assistant/assistant.service.ts) · [Transport](../apps/api/src/modules/assistant/assistant.transport.ts)
- **DHMAD.** Production validation disables payments and real payout execution. The existing authenticated qualification workflow separately verifies sandbox credentials and account association. The lab checks disabled provider status and reuses the mock-backed integration suite for payment, ledger, and webhook correctness. [Payment configuration](../apps/api/src/config/env.ts) · [Sandbox qualification](../.github/workflows/dhmad-sandbox-qualification.yml)
- **Wellbeing.** Artisane health readings are simulated inside the API. The website has no device or IoT connection, and k6 does not exercise these pages. [Wearable boundary](../docs/05-iot/wearable-overview.md)
- **Observability and tests.** The repository contains JSON request logs, liveness/readiness health checks, native worker checks, and systemd monitor and backup definitions. The host monitor checks native service state, local and public readiness, failed outbox and webhook work, TLS expiry, disk space, memory, load, and backup freshness. When configured, its systemd failure hook sends a generic HTTPS or Discord alert. No website Prometheus, Grafana deployment, or OpenTelemetry pipeline was found in the inspected configuration. The lab saves local samples without publishing a metrics endpoint. The current test layers include API and web unit tests, disposable PostgreSQL integration tests, and Playwright user journeys. The sibling Python and IoT repositories have their own CI workflows. [Monitoring](../docs/07-operations/monitoring.md) · [Host monitor](../scripts/ops/monitor.sh) · [API integration](../apps/api/test/integration.ts) · [Browser tests](../tests/e2e/)

## Run the lab

Use Linux, Node 24.20.0, pnpm 11.3.0, and the local Docker daemon in the `default` context. Docker host networking is needed for k6 to reach loopback. Start with 4 vCPUs, 8 GiB RAM, and 10 GiB available disk for builds, dependencies and images. These are runner sizing estimates. Keep the runner idle for repeatable comparisons.

```bash
pnpm install --frozen-lockfile
pnpm db:generate
pnpm --filter @nasj/contracts build

pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts smoke
pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts load
PERF_APPROVE_ADVANCED=yes pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts stress
PERF_APPROVE_ADVANCED=yes pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts spike
PERF_APPROVE_ADVANCED=yes pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts soak
PERF_APPROVE_ADVANCED=yes pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts breakpoint
```

- **Smoke** performs one complete iteration with one VU.
- **Load** maintains four VUs for 30 seconds. The pace approximates concurrent interactive users behind a synthetic catalog.
- **Stress** ramps to 15 VUs in three steps, holds for 30 seconds, then ramps down.
- **Spike** moves from two to 20 VUs in one second, holds for 20 seconds, then drops back.
- **Soak** holds five VUs for one hour.
- **Breakpoint** increases by six VUs every 30 seconds up to the 30-VU ceiling, then holds for another 30 seconds. A clean run finds no breakpoint within that envelope.

Profiles use a closed workload with a one-second pause after each iteration. k6 records observed request throughput. Each VU signs in using a distinct verified account and reuses its cookie. The suite searches the 40-item marketplace catalog and exercises commerce workspace and catalog projections. Frontend, readiness, provider status, and Nasouj requests run on the first and every eighth subsequent iteration per VU. The smoke verifies authorized provider status and Nasouj's expected degradation response. The finance account only reads provider status. No sandbox credentials are accepted by the lab launcher.

Set `PERF_MAX_VUS` to a lower positive VU ceiling for the chosen profile. Use `PERF_P95_MS` (default 750 ms), `PERF_ASSISTANT_P95_MS` (default 2,500 ms), and `PERF_ERROR_PERCENT` (default 1%) to set thresholds. Assertions must all pass. Runaway thresholds abort at 15% unexpected HTTP failures or a 5-second p99 after short sampling delays. Known degradation responses count as successful checks only when their expected status and body match. `PERF_API_ONLY=yes` isolates HTTP API measurements and skips the frontend build.

```bash
pnpm exec playwright install chromium
PERF_BROWSER=yes pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts smoke
PERF_ASSISTANT=timeout pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts smoke
PERF_CHECKOUT_RACE=yes pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts smoke
POSTGRES_TEST_IMAGE=postgres:16.11-alpine pnpm --filter @nasj/api test:integration
```

Playwright records navigation timings for the homepage and sign-in page and verifies the authenticated session. The timeout probe uses a disposable RabbitMQ with a one-second API deadline and validates the terminal NDJSON error. The marketplace race includes 100 two-request rounds and additional five-, ten-, and two-request replay rounds. It verifies persisted orders, lines, totals, events, notifications, and cart consumption. The existing integration suite checks capacity reservation and oversubscription, concurrent exact quote acceptance and duplicate B2B-order prevention, inventory custody and allocation, and mock-backed DHMAD webhook replay and settlement consistency.

## CI and operational setup

- **Pull requests** run smoke on a GitHub-hosted runner. **Scheduled checks** run load every Tuesday at 03:17 Tunis time. Both are independent from the release workflow.
- **Manual runs** select a profile on `main`. Configure the `performance-advanced` GitHub environment with required reviewers, prevent self-review if available, and set its `PERF_ADVANCED_ENABLED` variable to `yes`. Stress, spike, soak, breakpoint, and the opt-in correctness run wait for that environment job to succeed. The repository variables matching the three threshold names above override defaults.
- **After deployment**, set the trusted repository variable `PRODUCTION_PERF_ORIGIN` to the exact HTTPS origin of the existing public NASJ website. The separate job uses one GET each for readiness and the homepage, with no redirects, credentials, or retries. Probe failures appear in that job and cannot redeploy or roll back. The probe logs a skip when the origin is unconfigured.
- **Artifacts** are written under `.local/performance/` in a fresh directory per run. `k6.json` includes the latency distribution, throughput, per-journey thresholds, unexpected HTTP error rate, and assertion counts. `resources.jsonl` samples host CPU ticks, free memory, disk and network counters, native process CPU and RSS, Docker usage and restart counters, and PostgreSQL connections, transactions, deadlocks and waits. `browser.json`, `checkout-race.json`, and `correctness.log` appear when those checks run. Stress, spike, and breakpoint runs save timestamped `k6-timeseries.json` for inspecting individual load steps. PostgreSQL I/O timing requires `track_io_timing` to be enabled. Samples use cumulative OS counters, and attribution for shared-runner activity is limited.

## Historical baseline and risks (before Phase 3A)

### December 5, 2026 isolated baseline

The shared Linux runner used Node 24.20.0, PostgreSQL 16.11, and k6 1.5.0. These measurements describe a 40-product synthetic catalog on loopback. The API-only smoke used a deliberately silent broker. Full application smoke and load used the unconfigured-broker fallback.

- **Full application load, four VUs:** 428 requests in 30 seconds at 14.17 requests/s, 428 of 428 checks passed, and 0% unexpected HTTP failures. Overall p50 was 23.5 ms, p90 58.0 ms, p95 68.2 ms, p99 86.4 ms, and maximum 106.4 ms. Marketplace search p95 was 29.6 ms and commercial routes p95 was 73.3 ms.
- **Full application smoke, one VU:** 12 of 12 checks passed with 0% unexpected HTTP failures. Playwright also verified the sign-in flow.
- **API-only smoke, one VU:** 11 of 11 checks passed with 0% unexpected HTTP failures. The median was 13.1 ms and maximum 1,026.4 ms. The maximum was the deliberately timed-out Nasouj request, which returned a terminal NDJSON timeout and released its active-chat slot. The smoke sample contains one request per route.
- **Browser sample:** Homepage TTFB was 27.5 ms and first contentful paint was 120 ms. Sign-in TTFB was 120.9 ms and first contentful paint was 208 ms. Playwright submitted the sign-in form and verified the synthetic account session.
- **Load resource samples:** The API reached 507 MiB RSS, the Next.js process peaked at 250 MiB sampled RSS, and PostgreSQL reached 57.2 MiB, 6.0% Docker CPU and eight database connections. The container reported zero restarts and PostgreSQL reported zero deadlocks. Peak values come from periodic samples. Database network counters ended at 4.77 MB received and 4.42 MB transmitted. Reported I/O time was zero with default instrumentation.
- **Business correctness:** All 226 existing PostgreSQL integration scenarios passed, including capacity and inventory contention, exact quotation acceptance, B2B order creation and mock-backed DHMAD replay. In the new B2C checkout race, one round persisted one order and returned an empty-cart conflict. Two rounds returned successful responses to both requests and persisted two orders each. The opt-in invariant check fails on that result. Separately, the existing assistant integration passed against a private RabbitMQ and Python fake worker, and all 12 IoT simulator unit tests passed.

### Risks and remaining validation

- Serialize marketplace checkout per buyer cart and enforce persisted idempotency across retries. The checkout transaction currently reads the cart, creates orders and then deletes the cart rows. Under concurrency two transactions can read the same cart before either deletes it. Rerun the checkout race after correcting that transaction.
- Start query investigation with the commerce workspace projections and the PostgreSQL-backed rate limiter. The baseline sampled eight database connections and committed roughly 3,000 transactions across the run. Use a representative dataset and private PostgreSQL query statistics before tuning pool size, adding indexes or moving rate limits.
- Measure real Ollama inference, time to first streamed reply, broker backlog, and failure classifications in a dedicated model-enabled lab. The current k6 figures cover the API fallback and timeout. The fake-worker integration verifies successful streaming. DHMAD coverage uses the mock and existing sandbox preflight. Live sandbox network latency and positive ingestion throughput remain unmeasured. The physical telemetry route remains deliberately disabled.
- Run stress, spike, soak, and breakpoint on an approved isolated runner. All six k6 profile configurations were inspected successfully. Production capacity, VPS resource utilization, Nginx behavior under load, and the configured GitHub post-deployment probe require separate execution evidence. Validate runner provisioning and alert routing with the existing operator tooling before introducing exporters.

## Phase 2 qualification (historical)

### Checkout integrity

The original marketplace checkout used a PostgreSQL transaction but read approved cart lines without a lock. Under Read Committed, two requests could both read those lines, insert separate orders and events, then delete the same cart rows. The last delete could affect zero rows and still commit. At the observed baseline, this produced duplicate persisted orders in two of three rounds.

Checkout and cart line edits now take a PostgreSQL `FOR NO KEY UPDATE` lock on the buyer organization before reading or mutating the cart. Every cart has a stable organization row, including an empty cart. Locking the existing cart lines would leave gaps for newly inserted lines and would need a common lock order for multi-line carts. A transaction advisory lock could also serialize by cart, at the cost of another lock namespace and a convention that writers must follow. Serializable transactions would require explicit retry handling and provide less direct control over contention. Different buyer organizations use different locks.

The optional `Idempotency-Key` header uses the existing unique command outcome indexed by buyer organization, actor, operation, and key digest. The stored request digest detects conflicting reuse. The stored response retains the original order IDs even after the cart is empty. Clients can omit the header and still receive serialized checkout. The website reuses the same key when the open checkout form resubmits the same payload. Order rows, order lines, their initial events, cart consumption, coordinator in-app notifications and the command outcome commit together. The checkout only creates order requests. Inventory allocation and payment initiation belong to later operations. This change needs no schema migration.

### Measurements and tested revision

The lab used branch `fix/remove-duplicate-escrow-panel`, base commit `d7a13e5129084c2e6f0433c5addb0a335e3b97f0`, with Phase 1 and Phase 2 working-tree changes. The base commit alone does not identify the tested source. New runs include the branch, HEAD, dirty flag, fixture counts, seed duration, database bytes and index bytes in `fixture.json`.

- **Closed load, four VUs:** 428 requests, 14.18 requests/s, 412 successful operations at 13.65/s, and 16 expected degradations. Successful operation latency was 24.6 ms p50, 56.3 ms p90, 65.5 ms p95, and 88.1 ms p99. Unexpected HTTP failures were zero. Phase 1's 68.2 ms p95 included expected degradation traffic, so the success-only percentile measures a narrower population. The API peaked at 523 MiB RSS, with eight sampled PostgreSQL connections and zero deadlocks. The seed took 1.17 seconds and produced a 16.7 MB database with 3.86 MB of indexes. Evidence is under `.local/performance/load-tINJS7/`.
- **API-only arrival rate, four iterations/s:** 451 requests, 14.99 requests/s, 435 successful operations, 16 expected degradations, zero dropped iterations and zero unexpected HTTP failures. Successful-operation p50/p90/p95/p99 were 11.9/23.4/25.9/43.3 ms. Evidence is under `.local/performance/load-tgyD7g/`. The API-only and closed tests differ in topology and workload scheduling.
- All 103 contention rounds passed, including 100 two-request rounds. The final smoke also passed rollback, concurrent cart editing, independent buyers and replay assertions. Evidence is under `.local/performance/smoke-gAn6Ks/`. The regression uses concurrent HTTP requests with client-side fan-out and asserts persisted order cardinality, quantities, prices, events, notification count, and cart state. Its rollback fixture forces the nested order event write to fail and checks that both the cart and the idempotency scope remain retryable. The replay fixture checks an identical retry after completion and a conflicting retry with a changed payload.
- k6 reports successful operations, expected degradations and rate limits separately. The default emergency limits are 15% unexpected HTTP failures after five seconds and 5-second p99 after ten seconds. These remain emergency limits. Tight regression thresholds apply separately to successful operations and Nasouj fallback responses.
- Disposable PostgreSQL loads `pg_stat_statements` and enables I/O timing. `queries.json` records query fingerprints, calls, execution time and block-read statistics without exporting SQL text. `recovery.json` records post-load readiness and outbox counts. The final smoke recorded 2.7 ms post-run readiness and an empty outbox. This is a readiness probe after a smoke run, so it does not establish a recovery time distribution.

### Commands and open qualification

```bash
POSTGRES_TEST_IMAGE=postgres:16.11-alpine pnpm --filter @nasj/api test:integration
PERF_API_ONLY=yes PERF_CHECKOUT_RACE=yes pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts smoke
PERF_API_ONLY=yes PERF_ARRIVAL_RATE=4 pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts load
PERF_DATASET=medium PERF_DATASET_USERS=20 pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts load
```

The small, medium and large catalog presets contain 40, 400 and 4,000 synthetic products. The API-only large smoke passed 11 checks with eight accounts. Its seed took 2.68 seconds and produced an 18.0 MB database with 4.12 MB of indexes. Evidence is under `.local/performance/smoke-Ep5E8I/`. `PERF_DATASET_USERS` can increase the account pool independently up to 200. The lab currently scales users and marketplace products. For broader presets, proposed small/medium/large counts are 20/200/2,000 artisans, 100/2,000/20,000 historical orders with one to five lines, 40/800/8,000 quotations, 30/600/6,000 capacity reservations, 25/500/5,000 material lots, and up to 7/30/90 simulated wellness days per synthetic participant where supported. Build those fixtures from the existing domain test factories so references, authorization and conservation rules match real workflows.

Advanced profiles and progressive capacity qualification require an approved isolated runner. Start at 10 and 25 concurrent users. Qualify runner and database headroom before extending the present 30-VU cap to 50, 100 and 200. Maximum sustainable throughput, recovery under saturation, real Ollama inference, and actual DHMAD sandbox network latency remain unmeasured. The post-deploy probe still requires the exact authorized origin, and the GitHub advanced environment still requires reviewers and explicit enablement. Production received no qualification traffic.

## Phase 3A correctness and current qualification

The product lifecycle synchronization is implemented and the latest PostgreSQL integration suite passed. Product checkout/cart mutations and lifecycle transitions use the documented shared/conflicting product row locks. Checkout acquires product locks in stable ID order. The integration barrier uses PostgreSQL advisory locks and `pg_stat_activity` lock-wait observation; it does not depend on timing sleeps for serialization order.

### Correctness evidence

```bash
pnpm --filter @nasj/api typecheck
pnpm --filter @nasj/api typecheck:test
pnpm --filter @nasj/api test
POSTGRES_TEST_IMAGE=postgres:16.11-alpine pnpm --filter @nasj/api test:integration
```

The final integration invocation exited **0** in **223.56 seconds**: **227 scenarios passed, 0 failed, 0 skipped**. The API unit suite passed **275 tests**. The changed test gate avoids Prisma's unsupported PostgreSQL `void` result decoding: it acquires the transaction advisory lock with `SELECT 1 WHERE pg_advisory_xact_lock(...) IS NULL`, returning an integer row through `$queryRaw` instead of selecting the `void` value directly. The disposable trigger gates and lock probes are in [market-checkout.scenarios.ts](../apps/api/test/market-checkout.scenarios.ts); that scenario is registered by [integration.ts](../apps/api/test/integration.ts).

The deterministic PostgreSQL coverage includes:

- Checkout wins over archive, edit, and finance rejection; checkout persists one order, correct line and price snapshots, one initial event and one coordinator notification before the lifecycle change commits.
- Archive wins over checkout; checkout returns `CART_EMPTY` and persists no order, event, or notification.
- Cart insertion and quantity update each serialize against archive in both orders. Archive-first leaves no cart line; cart-first commits and archive then removes the line.
- Two independent buyers hold compatible product locks concurrently on the same product, check out independently, and each persist one correct order.
- Multi-product checkout snapshots all lines and totals; overlapping lifecycle transitions serialize without a deadlock.
- Lifecycle cleanup failure rolls back the product state and cart deletion together.
- Idempotent replay after archive returns the original order IDs without creating a second order.
- Partial checkout behavior is preserved: eligible lines become orders and ineligible lines are dropped; the buyer's whole cart is consumed. The API does not reject the whole checkout. This is documented in [api-architecture.md](../docs/02-architecture/api-architecture.md).

A separate, non-blocking UX backlog item is to ask the buyer to confirm when checkout removes cart lines that became ineligible. This is a product clarification only; this qualification did not change the API contract.

The latest 103-round checkout contention regression was rerun against the lifecycle implementation:

```bash
PERF_API_ONLY=yes PERF_CHECKOUT_RACE=yes PERF_JOURNEYS=marketplace,commercial,inventory pnpm exec tsx --tsconfig apps/api/tsconfig.json performance/scripts/run.ts smoke
```

All **103/103** contention rounds passed. Every round persisted one order and consumed the cart; concurrent losers received the expected `CART_EMPTY` conflict. Evidence: `.local/performance/smoke-24TJZC/checkout-race.json`. The runner uses buyer actors for this helper because the operator already has the unique coordinator affiliation required by the schema.

### Representative synthetic fixture

`PERF_DATASET=small` is the only preset validated locally. The fixed seed `20261205` generated exactly the target counts in **2,424 ms**. The disposable database measured **18,035,171 bytes** with **4,546,560 index bytes**. The fixture deliberately keeps marketplace orders, synthetic commerce orders, and procurement-managed orders in distinct lifecycle models. Seven separately reported workload-preparation rows (one offer order, one inventory order/offer/batch/requirement/lot, and one queued notification) support the measured API journeys and are excluded from historical target totals.

| Entity | Target | Actual |
|---|---:|---:|
| Products | 40 | 40 |
| Artisans | 20 | 20 |
| Historical orders | 100 | 100 (33 marketplace, 33 synthetic commerce, 34 procurement-managed) |
| Quotations | 40 | 40 (20 accepted) |
| Capacity reservations/offers | 30 | 30 |
| Production batches | — | 25 |
| Material lots | 25 | 25 |
| Material reservations | — | 30 |
| Wellness history | 7 days | 7 days for 4 synthetic actors, saved as a fixture artifact |

The fixture records role memberships, craft-skill edges, capacity periods, product/order/quote/offer/batch state distributions, material custody balances, actual counts, database/index size, deterministic seed, and seed duration. Runtime assertions verify foreign-key insertions, order-model totals, lifecycle pairings, capacity limits and inventory conservation. Wellness history remains deterministic simulated data in `wellness-history.json`; the API has no persisted event-history table. Medium and large targets are configured but have not been validated on this desktop.

Sources: [synthetic.ts](fixtures/synthetic.ts), [run.ts](scripts/run.ts). Artifact: `.local/performance/smoke-24TJZC/fixture.json`.

### Mixed read/write smoke and business metrics

The measured API-only smoke used one VU with role-correct synthetic buyer, operator, finance and artisan sessions. It ran marketplace search, cart update, checkout and same-key replay; RFQ creation, submission, review, quote and acceptance; production offer creation and artisan acceptance; inventory reservation and release. Writes carried CSRF tokens, origin, permissions, version fields and idempotency keys. The inventory reservation was released during the same journey. No payment or external provider was invoked.

The smoke recorded **21 HTTP requests (26.58 requests/s)** and **21/21 checks passed**, with **0 unexpected HTTP failures** and **0 rate limits**. It counted **11 successful business operations (13.92/s)**: one checkout (1.27/s), five quotation operations (6.33/s), two capacity operations (2.53/s), and three cart/inventory operations. Expected business conflicts are recorded independently and are not counted as successful operations; this single-VU smoke generated none. K6 reports `http_reqs`, `http_req_failed`, and `dropped_iterations` where the selected executor emits them; this one-iteration shared-iterations smoke has no `dropped_iterations` sample. Custom operation counters are recorded separately.

Post-run invariants passed: one checkout order with one line, one initial event and one coordinator notice; approved product references; no duplicate command outcomes or outbox/audit links; no duplicated synthetic notification; active capacity within declarations; and conserved material balances. Background processing drained **9/9** pending outbox events to `DELIVERED` and the local SMTP capture processed **1/1** synthetic notification to `SENT`. The measured background drain took **338 ms**; readiness returned in **2.2 ms** after drainage. `resources.jsonl` records PostgreSQL lock waits and connection utilization in addition to host, API, and container samples.

Evidence: `.local/performance/smoke-24TJZC/k6.json`, `invariants.json`, `background.json`, `recovery.json`, `resources.jsonl`, and `queries.json`. A smoke is functional qualification, not a capacity estimate. Same-buyer and shared-product concurrency are configurable through `PERF_MARKETPLACE_SAME_BUYER=yes` and `PERF_MARKETPLACE_SHARED_PRODUCT=yes`; they were not benchmarked at load on this host.

### Advanced runner gate

The read-only `preflight.py` records host headroom, Docker/cgroup state, active containers, candidate cleanliness, pinned k6 image and explicit API/database/k6 CPU and memory budgets. Stress, spike, soak and breakpoint launchers require explicit approval **and** `qualification.eligible=true`; approval cannot override a failed preflight. Advanced execution also requires the runner process to be inside finite cgroup v2 CPU/memory limits, Docker cgroup v2 for database/k6 limits, a clean committed HEAD, at least 8 logical CPUs, 32 GiB free RAM, 100 GiB free disk, and no running Docker containers. The script is read-only and will not stop unrelated workloads. The API shares the bounded runner process cgroup; PostgreSQL and k6 receive the explicit Docker budgets.

`node --test performance/scripts/advanced-gate.test.js` passes 3 tests, including approval-with-failed-preflight rejection. The current desktop remains unqualified: 12 logical CPUs, about 5.4 GiB free RAM at the latest check, multiple unrelated containers, a dirty tree, no finite process cgroup limits, and no explicit budgets. Current denial reasons are in `.local/performance/preflight-latest.json`. No advanced or progressive profile was run.

### Reproducible candidate and commit plan

The working tree remains dirty at base `d7a13e5129084c2e6f0433c5addb0a335e3b97f0`; no candidate commit exists. Keep the existing feature work and use a temporary branch/worktree or reviewed patch staging to form these separate commits:

1. **Existing feature changes:** partner landing content/assets and wellness UI/API. Preserve these as their own feature commit.
2. **Checkout correctness:** idempotent checkout and cart serialization.
3. **Product lifecycle synchronization:** shared checkout/cart locks and conflicting archive/edit/rejection locks.
4. **Deterministic concurrency regressions:** checkout race helper, lifecycle barriers and integration registration.
5. **Performance infrastructure:** k6 configuration, profiles, runner, sampling and workflow.
6. **Representative fixtures:** deterministic synthetic marketplace, artisan, order, quotation, offer, batch, inventory and wellness data.
7. **Mixed workloads and metrics:** authorized API journeys, business counters, background drainage and invariants.
8. **Runner safeguards:** read-only preflight, advanced gate and rejected-execution tests.
9. **Documentation:** Phase 3A results and API/operations notes.

Use hunk-level staging for shared files: `apps/api/src/modules/market/market.service.ts` contains checkout and lifecycle changes; `apps/api/test/integration.ts` registers both checkout and unrelated feature scenarios; `apps/api/test/support.ts` is shared integration infrastructure; `apps/api/src/app.module.ts` combines wellness registration with existing application modules; `README.md` contains unrelated feature documentation. `docs/02-architecture/api-architecture.md` contains the partial-checkout contract and other architecture notes. Review those diffs with `git diff -U0` and stage selected hunks only. Do not commit, push, merge or deploy until the reviewed candidate is approved.

Exact current correctness and performance source paths are [market.service.ts](../apps/api/src/modules/market/market.service.ts), [market-checkout.scenarios.ts](../apps/api/test/market-checkout.scenarios.ts), [synthetic.ts](fixtures/synthetic.ts), [suite.js](suite.js), [run.ts](scripts/run.ts), [preflight.py](scripts/preflight.py), and [advanced-gate.test.js](scripts/advanced-gate.test.js). The reviewed candidate is not yet reproducible from a commit because the tree is dirty; preparing and approving the commit plan is the remaining operator decision.
