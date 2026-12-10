# AI-P2.2 native load and AI-P2.3 fault qualification evidence

Status: **review gate failed; AI-P2 is not qualified**. The initial four native
scenarios ran on the disposable integration guest. Website p95 exceeded the retained
10% acceptance limit under both deployment controls, so the 20-trial matrix was not
started.

## Build and environment

- Qualification branch: `feat/nasj-deployment-availability`.
- Reviewed website PR #270 head: `40e22d8db183c2d447667fc05deb4f14e58acb0b`.
- Reviewed AI backend PR #3 head: `6c581fc9074d01a816041f8616627a1674a8940c`.
- These heads remain separate and unmerged. The disposable application package combined
  those exact feature trees with the accepted P2.1 prototype. It did not modify either
  feature PR worktree.
- Disposable package identities used for deployment and replay checks included
  `29929d37d6072a74fa63807ebf4d11a0e0d003d6`,
  `b7a88d95087026fab0e675c8600d51244425b211`,
  `e1f11f4fe11fb1eb894ffaba28e1528c1a490b91`, and
  `cc410abbe03c17d9f690dab1e8ee772d3de6b265`. They are local disposable identities for
  the same reviewed source integration, not hosted commits or D5 attestations.
- QEMU/KVM guest: 2 vCPU, 3,936 MiB RAM, Ubuntu 24.04, packaged NASJ API and web,
  PostgreSQL 16, real Nginx and systemd, separate backup disk, RabbitMQ, and one Python
  assistant worker. Six synthetic accounts were created; five were used by the load
  driver. The test provider was fake with an 80 ms per-chunk delay.
- To permit local test authentication, the disposable runtime used `NODE_ENV=test`,
  `ARCJET_ENABLED=false`, and a raised API rate cap. This does not represent production
  Arcjet or production throttling behavior. Live inference was not enabled.
- Workload command profile: 4 concurrent user loops, 250 ms think time, deterministic
  seed 2703, 35 seconds per measured workload; assistant cases ran one simultaneous
  NDJSON stream loop. The later steady controls used a 40-request/s start-rate cap.
  Users repeatedly loaded `/`,
  `/api/v1/me`, and `/api/v1/me/responsibilities`. Assistant requests used the actual
  `/api/v1/assistant/chat` NDJSON endpoint. No request replay was enabled.
- The load script explicitly forwards the disposable test cookie over the local HTTP
  tunnel because secure cookies are not sent by a browser cookie jar over that tunnel.
  Cookies and CSRF tokens are removed from saved JSONL output.
- Reproduction command used for the matched steady-plus-assistant control:

  ```sh
  python3 scripts/deploy/qualify-native-load.py \
    --base-url http://127.0.0.1:18088 --origin-url https://localhost \
    --accounts <workspace>/.qualification.Do1qD0/ai-p2.2-build/package/load-accounts.json \
    --output /tmp/steady.jsonl --duration-seconds 35 --concurrency 4 \
    --assistant-every 1 --assistant-concurrency 1 --think-time-ms 250 \
    --target-rps 40 --seed 2703
  ```

  The no-assistant control used the same command with
  `--output /tmp/baseline.jsonl --assistant-every 0`.

- Request-level JSONL was retained under
  `<workspace>/.qualification.Do1qD0/ai-p2.2-build/package/` with
  `baseline-40rps-35s.jsonl`, `assistant-40rps-35s.jsonl`,
  `deployment-no-assistant-requests.jsonl`,
  `deployment-assistant-requests.jsonl`, and
  `rollback-assistant-requests-qualified.jsonl`. Guest measurements are retained in
  `/var/lib/nasj-bluegreen/ai-p2.2-*.json` and
  `/var/lib/nasj-bluegreen/ai-p2.3-rollback-under-load-qualified.json` in the disposable
  VM overlay.

## Initial native trials

Each row is one run, not a multi-trial aggregate. Website percentiles are the observed
request latency distribution. `p95 delta` compares each deployment case to the matching
35-second steady case.

| Scenario | Duration / concurrency | Website req/s | Website p50 / p95 / p99 (ms) | Auth API p95 (ms) | Assistant streams | Errors | p95 vs baseline |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Steady website | 35 s / 4, 40 req/s cap | 12.083 | 4.99 / 8.49 / 13.14 | 27.94 | 0 | 0 | baseline |
| Steady + assistant | 35 s / 4 + 1 stream, 40 req/s cap | 11.748 | 4.39 / 6.86 / 9.54 | 23.38 | 16/16 done | 0 | -19.2% vs website baseline |
| Deployment + local backup, no assistant | 35 s / 4 | 13.252 | 4.29 / 10.78 / 17.56 | 53.13 | 0 | 0 | **+26.9%** |
| Deployment + local backup + assistant | 35 s / 4 + 1 stream | 12.773 | 4.53 / 12.16 / 21.41 | 57.60 | 16/16 done | 0 | **+77.3% vs steady + assistant** |

Assistant overhead against the matched deployment-and-backup control was +12.8% website
p95 (12.16 vs 10.78 ms), +21.9% p99 (21.41 vs 17.56 ms), and -3.6% website request
rate (12.773 vs 13.252 req/s). Deployment and backup raised website p95 26.9% over the
35-second steady website case and 77.3% over the 35-second steady-plus-assistant case.

The workload is closed-loop: its 40 req/s setting is a cap, not a guarantee. Observed
total rates were 36.477 req/s for steady website, 35.962 for steady-plus-assistant,
39.984 for deployment without assistant, and 39.034 for deployment with assistant.
Deployment cases therefore ran at a higher achieved rate, so these p95 comparisons are
conservative evidence of a latency regression, not perfectly rate-matched qualification.

The workload reports had zero HTTP errors. The assistant streams each ended in a `done`
event. Marker strings were unique per synthetic user and were not echoed into another
user's captured response. This is useful isolation evidence for this sample, not an
exhaustive cross-user security test.

## Resource measurements

CPU normalization: guest CPU is non-idle guest jiffies divided by total guest jiffies;
100% means both configured vCPUs are fully busy. Service CPU is cgroup CPU-time delta
divided by elapsed time times two vCPUs. Cgroup memory and whole-guest memory are reported
separately; the cgroup sum is not a substitute for guest `MemTotal - MemAvailable`.

| Scenario | Whole-guest CPU peak | Tracked cgroup CPU peak | Guest memory peak / total | Tracked cgroup memory peak | PostgreSQL max connections / probe p95 | Queue ready / unacked peak | Memory PSI some avg10 peak | I/O PSI some avg10 peak |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Steady website | 83.96% | 38.41% | 1,167,224,832 / 3,940,376,576 B | 686,583,808 B | 10 / 65.647 ms | 0 / 0 | 0.00 | 1.93 |
| Steady + assistant | 81.89% | 40.71% | 1,264,304,128 / 3,940,376,576 B | 747,831,296 B | 12 / 61.074 ms | 0 / 1 | 0.00 | 1.96 |
| Deployment + backup, no assistant | 100% | 97.90% | 1,494,372,352 / 3,940,376,576 B | 1,017,344,000 B | 11 / 57.312 ms | 0 / 0 | 1.25 | 2.94 |
| Deployment + backup + assistant | 100% | 93.17% | 1,560,711,168 / 3,940,376,576 B | 1,042,911,232 B | 16 / 58.444 ms | 0 / 1 | 0.36 | 2.95 |
| Final rollback under user + assistant load | 100% | 89.95% | 1,603,305,472 / 3,940,376,576 B | 1,111,347,200 B | 16 / 80.545 ms | 0 / 1 | 0.38 | 3.13 |

The deployment CPU peak is real saturation of the two-vCPU guest, not a cgroup
normalization artifact. Backup and candidate startup overlap the user workload; both
deployment trials reached 100% guest CPU. The supplied samples do not show OOM events,
but they do not establish safe sustained CPU headroom. Peak memory use remained below the
configured 3,936 MiB and no memory PSI full stall was recorded. This workload therefore
points to short CPU saturation and latency, rather than memory capacity, as the immediate
deployment acceptance problem.

Average sampled guest memory use was 1,135,379,735 B steady, 1,184,152,295 B steady with
assistant, 1,204,332,416 B during deployment without assistant, and 1,221,613,184 B during
deployment with assistant. The final rollback window averaged 1,302,942,100 B. Average
tracked cgroup memory for those same windows was 665,592,646 B, 720,870,164 B,
731,207,296 B, 746,648,192 B, and 818,472,239 B respectively. No service cgroup recorded
CPU quota throttling in the steady cases; the broker recorded four throttling events
without assistant and two with assistant during the two deployment samples.

PostgreSQL probe p95 is the local `SELECT count(*) FROM pg_stat_activity` probe, not
application query latency. It completed in all enhanced-sampler runs. The earlier
20-second exploratory runs used the original sampler and are not included in this table.

RabbitMQ and Python worker cgroup peaks during the steady assistant and deployment plus
assistant cases were:

| Service | Steady + assistant peak memory / CPU | Deployment + assistant peak memory / CPU |
| --- | ---: | ---: |
| RabbitMQ broker | 93,093,888 B / 2.554% | 92,815,360 B / 11.596% |
| Python assistant worker | 26,304,512 B / 0.823% | 26,300,416 B / 0.638% |

CPU is the peak sampled percentage of total two-vCPU capacity. The broker sample includes
the measurement tool's queue inspection calls; this small workload did not saturate the
broker and did not build a ready-message backlog.

## Cutover, streams, and rollback

Measured deployment without assistant: candidate API ready in 3.046 s, web in 0.788 s,
combined candidate readiness in 3.080 s, Nginx traffic switch in 0.048 s, and old-slot
drain in 0.137 s. With assistant load: API 3.553 s, web 0.535 s, combined readiness
3.662 s, switch 0.093 s, and drain 0.604 s. Both deployments completed candidate
readiness before switching and had zero failed public API or web probes.

Rollback was run under the same four user loops and one delayed assistant stream loop.
The final corrected run routed back to blue, returned `ROLLBACK_READY`, and recorded a
2.006 s old Nginx worker drain. Public API and web readiness had zero failures; the queue
probe had zero failures. One of 16 assistant NDJSON streams began before the routing
switch and finished 1.95 s after it with a final `done` event. The other 15 completed as
well. This establishes one stream surviving the measured rollback switch. It does not
establish a distribution of stream drain times or behavior at the 30 s timeout boundary.

The final guest commands were:

```sh
sudo /usr/local/sbin/nasj-bluegreen-prototype \
  /etc/nasj-bluegreen/config.json deploy \
  cc410abbe03c17d9f690dab1e8ee772d3de6b265
sudo /usr/local/bin/measure-blue-green.py \
  /etc/nasj-bluegreen/config.json \
  /var/lib/nasj-bluegreen/ai-p2.3-rollback-under-load-qualified.json -- \
  sh -c 'sudo /usr/local/sbin/nasj-bluegreen-prototype \
    /etc/nasj-bluegreen/config.json rollback; sleep 25'
```

They returned `DEPLOY_READY slot=green ... drain_seconds=0.063` and
`ROLLBACK_READY`; the final rollback state records `active_slot=blue` and
`drain_seconds=2.006`.

An earlier instrumented rollback sample showed 98.96% whole-guest CPU peak and the same
zero readiness failures. A subsequent attempt to redeploy its identical package was
rejected as `PROVENANCE_REPLAY_REJECTED`, as required. No replay control was disabled; a
fresh local qualification identity was packaged for the final measured run. The final
rollback run reached 100% whole-guest CPU. One additional attempted measurement found the
RabbitMQ CLI probe timed out and terminated that sampler thread; the monitor was hardened
to count timeouts, and the final run recorded zero queue-probe failures.

## Backup, migration, and worker evidence

- A disposable **nightly/local-only** encrypted backup completed on the separate backup
  disk and was restored to an isolated PostgreSQL instance; checksum and restore evidence
  were recorded by the existing backup tooling. Receipt `20261126T135034Z-9304de7f-9721-40b1-aaaf-939ac2c5e62e`
  records SHA-256 `f00f79ba7ca7e3b548599f911ffd36215cac203012d31b4c2f15c5d94cb800da`,
  549,272 bytes, and `location=same-vps`. This is not a release-bound migration
  authorization receipt.
- A release-bound backup invocation unexpectedly continued into the configured Neon
  refresh stage (`stage=neon`). That refresh was stopped before external action because it
  was outside this disposable workload authorization. The hook reported failure at that
  stage. Consequently, this run does **not** qualify the complete D5 release-bound/offsite
  backup flow, nor does it satisfy pre-migration backup authorization.
- The candidate had no unapplied migration requirement relative to the retained release;
  no migration was run. Local controller regression tests verified missing and mismatched
  migration approval is rejected. The deliberately authorized migration and genuine
  release-bound pre-migration backup path remain unqualified.
- The end-of-run `nasj_bluegreen` database size was 15,850,519 bytes. Per-scenario
  before/after database size snapshots were not captured, and assistant requests may have
  added conversation rows. Identical database size across the four cases is therefore
  not established.
- The Python assistant worker and RabbitMQ were active. The load produced a maximum
  unacknowledged message count of one and no ready backlog in the deployment trials. This
  does not exercise a long-running singleton job through a worker handover or prove
  duplicate-free completion under worker interruption.

## Fault qualification and code changes

Added executable changes on this branch:

- `scripts/deploy/qualify-native-load.py`: deterministic website/authenticated API and
  real NDJSON assistant load, with per-request start/end epochs and redacted output.
- `scripts/deploy/measure-blue-green.py`: guest CPU, service cgroup CPU/memory and
  throttling, whole-guest memory, PSI, PostgreSQL connections/latency, Rabbit queue
  depth/age, and readiness sampling. RabbitMQ CLI timeouts are now counted without
  terminating the sampler.
- `scripts/deploy/blue-green-prototype.py`: qualification-only receipt gate restricted
  to root-owned marker and receipts on hostname `nasj-staging`; records traffic-switch
  epoch and rollback drain duration. The production D5 verification path remains the
  default outside qualification mode. Existing corrected ordering still checks the
  previous API and web private readiness before routing rollback traffic.
- `scripts/deploy/test_blue_green_rollback_readiness.py`: four tests; API-unready and
  web-unready rollback cases assert no route switch, plus missing and mismatched
  migration approval cases.

Commands completed successfully:

```sh
python3 -m py_compile scripts/deploy/*.py
python3 scripts/deploy/test_blue_green_rollback_readiness.py
git diff --check
```

The four local regression tests passed. The accepted P2.1 evidence in
`ai-p2.1-executable-prototype-evidence.md` covers API startup failure, candidate
readiness failure, invalid Nginx config, post-switch rollback, interrupted-operation and
reboot recovery, duplicate/stale release rejection, and singleton lock behavior on its
own disposable clones. Those faults were not all rerun against the AI-integrated package.
Nginx reload failure, drain interruption, worker handover interruption with in-flight
jobs, database connection exhaustion, CPU/memory exhaustion, and broker/worker failure
remain unqualified here.

## Acceptance decision and next action

- Public readiness failures: 0 in measured load and final rollback windows.
- OOM events: none observed in the recorded guest kernel/service evidence.
- PostgreSQL probes: successful in all enhanced-sampler deployment and rollback windows.
- Encrypted backup and restore: local-only nightly path completed; the release-bound
  backup path did not complete because of the unexpected external Neon stage.
- Website p95 within 10% of comparable steady baseline: **failed** for both deployment
  cases (+42.8% without assistant, +61.1% with assistant).
- Streaming rollback: one stream crossed the final switch and completed; broader drain
  boundary qualification remains open.
- Worker singleton handover: not proven with an in-flight job.
- Migration recovery: no migration was needed or executed; pre-migration backup path
  remains open.

Do not proceed to the 20-trial matrix or recommend replacing the current deployment
helpers. Diagnose and correct the CPU/latency impact and resolve the backup authorization
path first. This evidence is local qualification only: no hosted CI run was produced for
these local artifacts, and no production change, PR merge, live inference, D6 merge, or
`INFRA_WORKFLOW_ENABLED` change was made.

## 2026-11-26 rate-matched optimization follow-up

These are exploratory single trials, not the five-trial-per-scenario matrix. They used the
actual packaged NASJ application on the 2-vCPU, 3,936-MiB disposable guest. The controlled
steady and scheduling-profile loads offered 36 total requests/s for 60 seconds with the
same four synthetic accounts, seed, public/authenticated request mix, and one fake assistant
stream every two seconds (30 assistant offers, included in the 36/s total). Workload
queues were bounded; the controlled trials accepted all 2,160 offers without queue drops.
The database was not restored to an identical snapshot between trials, so database growth
remains a limitation. Do not use these observations as final capacity acceptance.

| Scenario | Website p50 / p95 / p99 (ms) | Offered / accepted / dropped | Assistant streams | Errors |
| --- | ---: | ---: | ---: | ---: |
| Steady, no assistant, baseline scheduling | 7.63 / 9.53 / 21.50 | 2,160 / 2,160 / 0 | 0 | 0 |
| Steady with assistant, baseline scheduling | 7.29 / 9.34 / 22.41 | 2,160 / 2,160 / 0 | 30 / 30 complete | 0 |
| Backup attempt, no assistant (timing contaminated) | 6.19 / 9.44 / 19.85 | 2,160 / 2,160 / 0 | 0 | 0 |
| Backup attempt with assistant (backup finished before measured arrivals) | 6.10 / 8.80 / 19.48 | 2,160 / 2,160 / 0 | 30 / 30 complete | 0 |
| Prioritize-active profile, assistant, deployment lock held | 7.52 / 9.91 / 21.45 | 2,160 / 2,160 / 0 | 30 / 30 complete | 0 |

The first two steady trials show no incremental website p95 penalty in this one-sample
comparison (-2.0%). The two backup rows are not concurrent backup/load trials and cannot
be used to claim backup acceptance: the assistant trial's local nightly backup completed
before its measured open-loop arrivals; the no-assistant window also contained an
additional backup invocation whose trigger was not attributable to this run. Neither the
steady result nor any other observation clears the repeated-trial gate. The prioritize-active
profile did not improve p95 versus the baseline-scheduling assistant trial (+6.1%); that
comparison also crossed an active-release change and is not a paired same-artifact result.
CPUWeight/IOWeight scheduling remains experimental. The guest uses `mq-deadline`; the
trial did not establish an IOWeight benefit, and no scheduler change is recommended.

| Scenario | Peak guest busy CPU (% of 2-vCPU capacity) | Peak I/O wait | Peak steal | CPU PSI some avg10 | Peak guest memory used | PostgreSQL max connections / probe p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Steady, no assistant | 82.86% | 6.38% | 2.00% | 4.77 | 1.11 GB | 9 / 30.30 ms |
| Steady with assistant | 98.23% | 21.15% | 2.08% | 7.80 | 1.18 GB | 12 / 30.59 ms |
| Backup, no assistant | 100.00% | 12.00% | 1.96% | 9.33 | 1.30 GB | 10 / 32.92 ms |
| Backup with assistant | 97.59% | 8.16% | 2.04% | 10.22 | 1.30 GB | 11 / 29.57 ms |
| Prioritize-active profile, assistant, lock held | 82.28% | 6.00% | 4.08% | 5.19 | 1.23 GB | 11 / 30.34 ms |

The sampler recorded zero public API/web readiness failures and zero PostgreSQL probe
failures in these controlled windows. No OOM was observed. RabbitMQ queue depth was sampled
every five seconds; the highest ready count was zero and unacknowledged count was two.
Transient queue peaks shorter than the sampling interval may be missed.

### Observed overlapping cutover failure

An additional assistant trial overlapped a blue-to-green deployment and local nightly
backup on the disposable guest. It is not a controlled trial and is reported separately.
Traffic switched at epoch `1795705150.550`; all 15 assistant calls offered before the
switch returned HTTP 200 and completed, while all 15 offered after it returned HTTP 429.
Website p50/p95/p99 were 7.40 / 13.72 / 90.76 ms, versus 9.53 ms p95 in the no-assistant
steady sample (+44.0%). The workload accepted 2,160 scheduled offers but had 15 HTTP 429s.
Public readiness probes had zero failures. The sampler recorded 100% peak guest busy CPU,
CPU PSI some avg10 42.71, 1.71 GB peak guest memory used, 22 PostgreSQL connections and
47.51 ms PostgreSQL probe p95. No OOM or failed PostgreSQL probe was recorded.

HTTP 200 before cutover and HTTP 429 after it points to a candidate-release or cutover
interaction in the assistant request path, alongside short-lived CPU/DB pressure. CPU is
not established as the sole cause. The candidate SHA in persistent guest state was
`ed0dfdce2d1671c2fa96e84d4b689e61747d7057`; the disposable controller recovered that state
and public readiness returned `{"status":"ready"}`. Isolate and diagnose the post-switch
request-path behavior before repeating this trial.

### Evidence files and implementation changes

Raw workload JSONL and monitor JSON are retained privately under
`.qualification.Do1qD0/ai-p2.2-build/package/`; monitor copies used for this follow-up are
in `native-final/`. The monitor records process/service CPU, CPU busy, I/O wait and steal
separately, PSI, cgroup memory/throttling, PostgreSQL, RabbitMQ and readiness. Assistant
response bodies are retained only as SHA-256 and length; credentials, cookies and CSRF
values are excluded. The open-loop driver records offered/accepted/dropped work, per-request
queue delay and offer-to-finish latency.

The disposable-only CPU scheduling policy was reset after its trial. The active guest
release remains in the green slot and was recovered with `nasj-bluegreen-prototype recover`;
active API, web, Nginx and worker are healthy. The nightly backup service returned success
and `NASJ_BACKUP_READY` receipt
`20261126T150956Z-3ff65b46-bc17-4412-ada7-856ec38d99db`. It is a same-VPS nightly backup,
not the release-bound off-host pre-migration backup required by D5.

The focus set remains incomplete: rate-matched deployment-only and deployment-plus-backup
trials against a fixed restored database fixture were not completed. The overlapping
cutover sample failed, and the five-trial or 20-trial matrix has not started. Diagnose the
post-switch HTTP 429 behavior, stabilize one exact packaged release and database fixture,
then rerun controlled cutover/backup trials before asking for AI-P2 acceptance. Do not
relax the existing latency gate.

### 2026-11-26 additional matched repeat and outbox handover

The guest was recovered to a healthy green active slot. The disposable
`prioritize-active` systemd profile remained applied for the following exploratory repeats;
it raises priority for the active API/web and PostgreSQL, and caps candidate and backup
services. These remain single samples, with the same database-growth limitation noted
above. One website-only repeat initially omitted the driver's `--assistant-every 1`
enable flag; it is retained as a website-only result and is not used as an assistant
control.

| Scenario | Website p50 / p95 / p99 (ms) | Offered / accepted / dropped | Assistant streams | Errors |
| --- | ---: | ---: | ---: | ---: |
| Prioritize-active repeat, assistant enabled | 5.83 / 8.09 / 19.28 | 2,160 / 2,160 / 0 | 30 / 30 complete | 0 |
| Prioritize-active repeat during local encrypted backup | 5.88 / 8.00 / 20.11 | 2,160 / 2,160 / 0 | 30 / 30 complete | 0 |

Both trials offered exactly 36 requests/s for 60 seconds, including 0.5 assistant streams/s,
using four user actors, bounded queues, and seed 2703/2704. Neither recorded queue drops,
cross-user marker leaks, or fixed API error codes. Assistant completion p95 was 2,174 ms
and 2,174 ms respectively. The backup trial ran the guest's local nightly backup service,
which completed successfully (exit status 0); the monitor observed 89.87% peak whole-guest
CPU, 1.30 GB peak guest memory, nine PostgreSQL connections, 26.33 ms PostgreSQL probe
p95, and no readiness, PostgreSQL, or RabbitMQ probe failures. The restore subprocess was
the largest sampled CPU consumer. This does not qualify release-bound off-host backup.

The follow-up also inserted one isolated synthetic non-commerce outbox event into the
disposable guest database. A temporary database trigger delayed its receipt insert by
approximately eight seconds while the green worker was stopped and the blue worker
started. The old worker drained the in-flight transaction before stopping; the event
finished `DELIVERED`, with one attempt, one receipt, and 8,034 ms consumer duration. The
blue worker remained active and found no pending duplicate. The temporary trigger and
function were removed. This verifies one graceful in-flight outbox drain and handover; it
does not prove recovery from forced worker termination or a commerce projection job.

The repeats are encouraging but do not erase the prior +14.7% cutover p95 sample or 100%
CPU deployment peaks. The resource profile is still experimental, and the comparisons are
not a fixed-fixture paired deployment matrix. AI-P2 remains unqualified; do not start the
20-trial matrix until the controlled deployment/backup latency gate passes repeatedly.

### Qualification isolation follow-up, 2026-11-26

The earlier HTTP 429 cutover result has now been traced to overlapping qualification runs.
The retained access log shows 20 assistant HTTP 429 responses with 138-byte bodies and 40
successful assistant responses while the worker logged 40 completed jobs. The two
simultaneous workload files each use synthetic actor index 4 and seed 2703:
`ai-p2.2-rate-matched-priority-assistant-36rps-60s.jsonl` has 15 HTTP 200s followed by
15 HTTP 429s, while `rate-matched-priority-deploy-localbackup-36rps-60s.jsonl` has five
HTTP 429s followed by 25 HTTP 200s. Their offered requests overlap across the 14:59:10 UTC
traffic switch. This explains the earlier report's 15 post-switch 429s: the other
concurrent driver was competing for the same actor at the same time.

The deployed endpoint's 138-byte error response matches the NASJ assistant service's
`ASSISTANT_BUSY` response, which is returned when that actor already has an active stream.
This is expected actor-scoped concurrency enforcement. The evidence does not show that
cutover changed API rate-limit or authorization behavior. The previous raw workload driver
did not retain the HTTP error code, so individual responses cannot be attributed back to a
specific process. No application limit or authorization rule was weakened.

`scripts/deploy/measure-blue-green.py` now requires `--run-id` and a per-trial `--manifest`,
takes an exclusive guest-wide flock before sampling and running the operation, refuses
overlapping measurements, and refuses to overwrite a prior output file. The manifest pins
the controller revision, candidate release, workload script, database fixture, scheduling
configuration, and monitor script by revision or SHA-256. The monitor checks every pinned
file before and after the trial and marks any result invalid if a pin or the manifest changes.
Use the default lock `/run/nasj-bluegreen/qualification.lock`; include deployment, backup,
and workload operations inside this monitored command. The focused lock and manifest
regression tests passed on 2026-11-26. Later rate-matched runs using distinct synthetic
actors had zero assistant 429s, but a fixed-fixture cutover trial using the lock-enabled
harness is still pending.

For this continuation, run `qual-20261126T215631Z-4998050f` acquired the workspace
qualification lock. A read-only connection to the isolated synthetic Neon project
confirmed PostgreSQL 18.7 and the `neondb` database over the direct TLS-verified endpoint;
the production recovery destination was not contacted. The VM was inspected through a
QEMU snapshot overlay and shut down; the original guest and backup image timestamps remain
unchanged. No capacity trial was started because the exact fixture and scheduling profile
still need to be pinned. AI-P2 remains unqualified.

## Continuation status — 2026-11-27

The fixed synthetic fixture was subsequently restored independently and verified; its
SHA-256 is `971d56ec5dadc8f2d4326ccf97f037c97051d9dac1443f55cb5a626bc96e0896`.
The release-bound synthetic Neon backup was independently recovered and the full
backup lifecycle was exercised under load. These results apply to their recorded inputs;
they do not qualify a new deployment or migration automatically.

The unqualified load driver now uses bounded isolated HTTP workers and incremental
request evidence. In local regression tests it bounded DNS, connection, TLS, header and
stream stalls, and retained an incomplete ledger after interruption. A 15-second guest
smoke run at 36 requests/s accounted for all 540 offered requests, including six completed
assistant streams, with no reported errors. This was not a matched performance trial.
The committed AI worker correction is `cf5210ffb35573ae0b72f419e72ac6c1ab699311`.

An isolated RabbitMQ disk-alarm experiment recorded blocked publication, alarm clearance,
publisher recovery and a subsequent successful publication without changing broker
thresholds. API-level alarm behavior remains to be qualified. The historical 60-second
incident remains unresolved; a later reproduction was caused by a RabbitMQ disk alarm.

Disposable controller experiments covered a normal cutover and rollback with an active
stream. A forced one-second drain expiration subsequently returned to a ready slot while
the original stream completed after a targeted rollback-generation correction. Other
drain faults, combined workloads, migration protection and the 20-trial matrix remain
open. AI-P2 remains unqualified, and the original 10% website p95 gate remains in force.
Raw evidence and exact exploratory inputs are in the private qualification workspace.

A later disposable guest fault test used the committed worker with a delayed fake
provider. At 3,500,261,376 free bytes, deployment preflight refused to start and
RabbitMQ reported a disk alarm with a blocked publisher. The API returned the expected
`503 ASSISTANT_UNAVAILABLE` in 60.021 seconds. After the test filler was removed, the
alarm cleared and a subsequent assistant stream completed with HTTP 200. The broker's
thresholds were unchanged. This injected fault is not a normal workload result.

A subsequent disposable migration test used synthetic release
`7fafc9f4aee2533a1c0670c535969aee46254338` with one harmless test-table migration.
Without release-specific approval the pending migration was rejected. With synthetic
approval, the real backup hook produced matching release-bound local and isolated-Neon
receipts before the migration completed with the expected checksum. The retained encrypted
archive has SHA-256 `2c89cba254c4a124041c2733d00e931e20b3844d2ada71255d69d046aed610e6`.
An independent TLS-verified query of the restored synthetic database found the original
146 tables and 44 completed migrations and confirmed that the test table was absent.
The test release was rolled back and the fixture restored. This evidence does not
constitute production migration approval.

In separate disposable faults, a stopped assistant worker returned the expected 503
within 71 ms, and stopping the broker returned it within 20 ms. After the worker was
started and its queue consumer registered, subsequent streams completed. Restarting the
broker alone did not restart its dependent worker in this guest; starting both services
and waiting for consumer registration recovered the test. These are injected fault
results, not normal workload successes.

## Continuation through 2026-12-01

The prewarmed load driver and baseline scheduling produced matched website p95 values of
10.12 ms control and 12.29 ms deployment (+21.44%) at 36 requests/s. A reversible candidate
CPU-quota experiment measured 9.97/11.26 ms (+12.94%), and a candidate `Nice=10` experiment
measured 10.05/12.64 ms (+25.77%). Each run accounted for all 2,160 requests with zero
errors and zero failed readiness or PostgreSQL probes. Neither experiment passed the
unchanged 10% p95 gate; their guest-only settings were reverted. Earlier measurements with
worker startup inside the load window remain exploratory because that driver behavior
confounded first-window latency.

A separate 600-second run overlapped a deployment and the complete synthetic off-host
backup lifecycle with 36 requests/s and assistant load. All 21,600 requests and 300
assistant streams completed, with zero reported errors, failed readiness probes or failed
PostgreSQL probes; website p95 was 10.29 ms. The release-bound local and offsite backup
receipts matched and the retained encrypted archive was checksum verified. This single run
has no same-duration, same-mix paired control and does not clear the matched performance
gate or qualify the matrix. AI-P2 remains unqualified.
