# NASJ wellness release owner runbook

This runbook records the release boundary and the owner actions needed before physical
qualification or production activation. It is evidence-based, not an implementation claim.
The authoritative feature IDs are in [`FEATURE-MAP.md`](FEATURE-MAP.md); accepted and proposed
architecture decisions are indexed in [`adr/README.md`](adr/README.md).

### Repository snapshot

The status below was checked on 2026-12-07. Merged baseline and unmerged candidates are kept
separate:

| Repository state | Revision | Scope used in this runbook |
| --- | --- | --- |
| Website `origin/main` after PR #309 | `1ad3a9664d09405aae66e7a5965e841f5c2406b7` | Includes PR #307 wellness baseline and PR #309 deployment-documentation clarification; physical telemetry remains disabled. |
| Website local candidate `codex/wellness-device-api` | `abcce7abc7dfd610b36cd97365a6072f9ee59542` | Based on website `origin/main`; adds wearer-scoped non-secret device details only. Not merged. |
| IoT `origin/main` | `90ea8551699d833e4a18072366edaad3d0b76c28` | Baseline firmware before the new journal/credential adapters. |
| IoT local candidate `codex/wellness-final-engineering` | `85637144e169d4f5e9adfd67426ae6d2b0d9d523` | Includes journal `c54e9ed48c03ec4802ab6dda271dba8d4fd7e94c`, encrypted credential/Wi-Fi storage, and default-off Wi-Fi/HTTPS adapters with strict partial-ack handling. Not merged. |
| AI backend local candidate `codex/wellness-qualification-retention` | `bcfa3efbc4b4015eea9a31fb042453d419595885` | Based on the existing AI MLOps PR branch; records a retained local M02 bundle and 30/30 artifact-backed tests. Hosted M02 retrieval remains blocked. Not merged. |

These revisions establish code/documentation state only. They do not establish a production
deployment, physical hardware result, or authorization.

## Current release boundary

- The released wellness wire contract is immutable `1.1.0`. Optional motion-feature observations
  remain a proposed additive `1.2.0` artifact; no consumer or physical collection is authorized by
  that proposal. See [`README.md`](README.md) and [`v1.2.0-proposal/README.md`](v1.2.0-proposal/README.md).
- The firmware repository describes an ESP32-S3 target and MPU6050 six-axis IMU, 20 Hz sampling,
  and a 40-sample/20-sample-stride activity window. Baseline IoT `origin/main` selects a 4 MB flash
  configuration and a custom partition table with a 24 KiB NVS partition, PHY data and a factory
  app partition. The unmerged IoT candidate adds an encrypted 1.5 MiB `wellness` partition for a
  dual-bank journal and a separate encrypted 24 KiB `credentials` partition. These are build
  settings, not verified specifications for a particular bracelet.
- The exact board/module revision, PSRAM, battery/charger, button, vibration actuator, buzzer,
  display, and physical wiring beyond the documented MPU6050 pin defaults are not established in
  the canonical release evidence. The candidate's product defaults keep Wi-Fi and Bluetooth
  disabled. At IoT candidate `8563714`, the journal, encrypted credential, Wi-Fi station, and
  certificate-verified HTTPS telemetry services compile, but `app_main` does not initialize or
  wire them into acquisition, reminders, or synchronization. The sensor, replay, and Wi-Fi
  footprint builds are not an integrated app target. No key provisioning, physical power-cut, or
  board qualification is shown.
- The local IoT candidate resource report at `8563714` explains that the reported
  `16,383/16,384 B` dedicated IRAM figure is the remaining capacity in the dedicated IRAM region,
  not the total executable instruction-memory budget. Its supplied linker-map interpretation says
  `.iram0.text` is `0xd397` (`54,167 B`) from `0x40374404`: `15,356 B` fits the
  dedicated region, while `38,811 B` is placed in shared D/IRAM. This matches `idf.py size`
  (`IRAM .text=15,356 B`, vectors `1,027 B`, `DIRAM .text=38,811 B`). The linker maps shared
  D/IRAM at `0x40378000`; `287,176 B` remains there, but that region also serves data/heap. These
  are static linker figures, not runtime free-heap, stack, Wi-Fi/TLS, or stability measurements.
  Candidate `8563714` records the final ESP-IDF 5.3.2 sensor, replay,
  and Wi-Fi footprint builds passing, plus GCC and Clang host tests and GCC ASan/UBSan passing.
  Final app images are 268,288 B, 225,456 B, and 737,968 B; the Wi-Fi footprint probe uses 85,400 /
  341,760 B static DIRAM (24.99%). Link-map inspection confirms the new services are not linked
  into `app_main`. Runtime heap/stack, radio/TLS, connected 20 Hz behavior, and physical
  measurements remain unqualified; the integrated-target and full resource-budget gates remain
  partial.
- Website `origin/main` at `1ad3a96` includes persistent simulator ingestion and consent-gated
  device routes: an authenticated wearer can create a one-use pairing challenge that expires after
  ten minutes; pairing consumes it once and requires collection plus synchronization consent;
  owner-scoped credential rotation and revocation are implemented. These server routes are not
  physical firmware provisioning. The telemetry path still rejects physical provenance under
  `PHYSICAL_INGESTION_DISABLED`; the API's own direct physical-ingestion path returns 503.
- The separate, unmerged website candidate `abcce7a` adds only wearer-scoped, non-secret device
  details. Neither that candidate nor merged `origin/main` defines a device-specific settings or
  capability contract. Firmware transport is not integrated. Server-side consent enforcement does
  not by itself establish a retention/deletion policy for physical device queues or collected data.
- The separate AI backend candidate `bcfa3ef` records a locally retained artifact-backed bundle
  with 30 passed, 0 failed, and 0 skipped tests. Its evidence file pins the bundle's source AI
  revision to `585c3110fd9686bffcbefd91138750b541385db7` and IoT model-header revision to
  `d28b5ae7e508ceb87f7218353f56bb8b286a1344`; the retained archive SHA-256 is
  `a5c203c91e67a930139b12c971ce17ca67a20121368c3411c6e5e501d114e3ad`. This local result does not
  pass hosted M02 retrieval: an authorized immutable HTTPS location and trusted URL/digest remain
  required. The evidence record is `ai-backend/docs/evidence/wellness-qualification-retained-2026-12-07.json`.
- No model is approved for operational inference. TinyML remains disabled pending its own
  qualification and activation decision. Kumo Phase 2 is closed with negative operational
  qualification; see [ADR 0014](adr/0014-kumo-imu-worker-qualification-proposal.md). ADRs 0012,
  0013 and 0014 remain proposed until the named reviewers accept them.
- Do not introduce RabbitMQ or a Python wellness worker for this release. The current local outbox
  description does not establish a wellness broker topology. TypeScript remains the sole owner of
  operational daily and weekly summaries.

## Hardware and firmware gates

Before anyone calls a firmware image a physical-device release candidate, the hardware owner must
attach a dated, reviewable inventory to the candidate record:

1. Board manufacturer, exact ESP32-S3 module/board revision, flash size, PSRAM presence/size, and
   the board schematic or pin map.
2. IMU part and breakout revision, I2C address/pins, supply voltage, pull-ups, and measured sample
   rate/units. Record button and actuator/display parts and GPIOs, or mark each absent.
3. Battery, charger, protection circuit, and expected power profile. Do not infer endurance or
   thermal behavior from host tests or a target build.
4. Firmware source commit, ESP-IDF version, sdkconfig/partition-table digests, binary digest,
   flash/IRAM/DIRAM report, and the exact board used for any physical result.

The current firmware guide's target build and MPU6050 bring-up commands are in
`iot/firmware/README.md` in the IoT repository. Candidate `8563714` has host and target-component
evidence for a flash journal, encrypted NVS credential storage, default-off station service, and
HTTPS telemetry client. These are not initialized or called by the firmware application. The
sensor, replay, and Wi-Fi footprint builds do not link them into an integrated transport app. The
server's merged pairing/rotation/revocation routes do not provision this firmware. Before a
physical telemetry gate can be considered, firmware and API owners must provide separate evidence
for:

- a device-side provisioning flow integrated with the server's ten-minute single-use challenge,
  with replay resistance, identity binding, revocation, re-pairing and factory-reset behavior;
- wiring the candidate encrypted credential storage into the app, with key/config provisioning,
  safe initialization failure, interrupted update/corruption handling, deletion, and key-management
  assumptions;
- a flash-backed bounded event journal with crash recovery, integrity checks, ordered replay,
  committed acknowledgments, partial-ack handling, explicit discard, and measured wear/capacity;
- wiring the existing certificate-bundle/hostname-verified HTTP client into a dedicated network
  task, adding a trusted time source (the candidate SNTP gate is unauthenticated), and qualifying
  real endpoint responses, retry scheduling, and non-blocking sensor/reminder operation;
- an integrated application target build and fault-injection evidence, followed by physical tests
  on the exact inventoried hardware;
- a defined device-settings/capabilities contract and server flow, if settings synchronization is
  required. Do not infer one from wearer-level website settings.

Until those artifacts exist, keep production Wi-Fi/BLE telemetry off and do not flash a candidate
onto a wearer device.

## Consent, retention, and threat model gates

Contract 1.1.0 distinguishes `summary_access_allowed`, `collection_enabled`, `sync_enabled`, and
`research_opt_in`; settings default collection, sync, and research opt-in to false. Those flags do
not by themselves provide a consent notice, prove withdrawal propagation to a device, define a
wearable-data retention schedule, or implement deletion of queued/device/server observations.
The general [`data-retention.md`](../data-retention.md) explicitly leaves local wearable consent
and storage outside the commerce platform. Do not reuse its proposed commercial retention periods
as wellness retention policy.

Before approving any real motion-feature collection, the privacy/governance owner and security
owner must jointly record:

- purpose, fields, provenance, wearer-facing notice, separate optional research consent, lawful
  basis/authority, access roles, processors/hosting region, and whether derived features are
  retained;
- a field-by-field retention period and deletion path covering device queue, API, database,
  backups, exports, logs, and research copies; how withdrawal stops future capture/sync and how a
  wearer can discard local queued data without being forced to transmit it;
- a threat model for nearby attackers, stolen/reset devices, credential theft/replay, forged or
  cross-wearer device identity, network interception, malicious/malformed feature payloads, API
  abuse, unauthorized internal access, backup exposure, and inference misuse;
- controls and evidence for secure pairing, scoped device credentials, TLS, server-side consent
  and ownership checks, strict schema/size/rate limits, replay/idempotency, revocation races,
  encryption at rest/in transit, audit/log minimization, incident response, and safe failure.

Any health or motion data must remain outside artisan ranking, productivity scoring, allocation,
pricing, compensation, and eligibility decisions. No raw IMU, PPG, EDA, or GSR capture is authorized
by the current release documents.

## Data path and deployment boundary

The merged website `origin/main` at `1ad3a96` has durable simulator event ingestion and consent,
pairing-challenge, rotation, and revocation routes. It deliberately does not enable physical
provenance; physical telemetry remains rejected. The local website candidate `abcce7a` adds
wearer-scoped non-secret device details, but is not merged. Device-specific settings and capability
semantics remain undefined. The IoT candidate's journal and credential adapters compile and have
host qualification, but are not connected to this API or initialized by the firmware application;
the three target variants are not an integrated transport build. No production Python worker or
Kumo queue is justified.
Verify the actual selected website candidate's Prisma schema, migrations, deployment workflow, and
migration history before release; do not copy an earlier migration name or hosted-run result into a
release record unless it exists at the selected revision.

The release owner must assemble one candidate record containing:

1. Exact website, AI backend, IoT, and docs commit SHAs; branch/PR links; clean/dirty state; and
   required-check results at those SHAs. Preserve unrelated changes and keep IoT qualification
   local/manual.
2. The contract release and manifest digest each consumer vendors. Run the contract commands in
   [`README.md`](README.md), including manifest verification and fixture validation; do not edit
   released `v1/` files under version `1.1.0`.
3. Exact migration files and checksums from the candidate, additive/backward-compatibility review,
   authorization record, encrypted off-host backup evidence, isolated restore evidence, and the
   named rollback/forward-fix procedure. Do not apply a production migration from this runbook.
4. Reviewed deployment-helper source revision and checksum, current installed-helper checksum,
   backup/restore steps, deployment lock and pending-transaction checks, and a tested rollback
   record. Do not install or replace `/usr/local/sbin/nasj-deploy` without separate explicit
   authorization.
5. Website and AI automatic deployment settings/triggers as observed at release time, required
   environment protections/approvals, and proof the candidate cannot deploy before authorization.
   Do not change repository settings or trigger production deployment as part of documentation.
6. Initial release configuration showing physical telemetry and model activation disabled, plus
   health/readiness, commercial regression, and existing DHMAD sandbox checks for the selected
   website candidate.

No production deployment, migration, helper installation, live-device pairing, real telemetry
collection, or model activation is authorized by this document.

## Kumo closure and future reopening criteria

ADR 0014 records IMU input compatibility for the tested numeric-feature configuration, not an
operationally qualified detector. Its exploratory synthetic comparison reports point-level F1
0.047 for Kumo versus 0.841 for rolling MAD, and event recall 0/4 versus 4/4; the evaluation was
not participant-disjoint, and Kumo peak RSS was 893 MB against the proposed 512 MB budget. Keep
point-level and event-level measures distinct. The MLflow run ID in ADR 0014 is a locator, not by
itself evidence that the tracking service or run artifacts are currently reachable and retained.

Reopen Kumo only when an owner supplies independently labeled representative artisan-motion data,
a frozen evaluation policy, participant-separated evaluation, reproducible access to the pinned
SDK/checkpoint/artifacts, measured resource fit under production-representative assumptions, a
verified release for the intended runtime, physically validated input compatibility, approved
collection/consent/retention, and explicit activation authorization. Do not tune on consumed
holdouts, equate WISDM activity labels or synthetic injections with anomaly ground truth, provision
a production worker/queue, or change ADR status by implementation alone.

## Owner actions and sign-off order

Complete and attach these artifacts in order. Stop at an external gate; do not mark it passed from
documentation alone.

| Order | Owner | Required artifact / decision | Release consequence until complete |
| --- | --- | --- | --- |
| 1 | Release integrator | Candidate SHAs, PR/check evidence, contract pins, actual migration list, current deployment controls | No final candidate or merge order claim |
| 2 | Hardware owner | Exact board/BOM/schematic and measured physical inventory above | Physical hardware remains unqualified |
| 3 | Firmware/security owners | Wire candidate journal and encrypted NVS adapters into the app; provide key provisioning, pairing protocol, verified HTTPS, integrated target and fault-injection evidence | No physical telemetry or production device pairing |
| 4 | API/data owner | Merged baseline has consent-gated simulator pairing, rotation/revocation and simulator ingestion; define device-specific settings/capabilities if needed, then qualify physical ingestion and deletion/retention behavior | Physical provenance stays rejected |
| 5 | Privacy/governance owner | Approved notice, purpose, optional research consent, retention/deletion schedule, access and processor review | No real wearer data collection |
| 6 | Independent evaluators/model owner | TinyML and anomaly qualification against frozen criteria on independent representative data; signed model release only if passed | Model inference stays disabled; Kumo stays research-only |
| 7 | Security/release reviewers | Threat-model review, ADR 0012/0013/0014 disposition, deployment-helper and recovery review, repository/environment authorization | No production deployment or ADR acceptance |
| 8 | Production owner | Explicit deployment and migration authorization after backup/restore, readiness, rollback, and commercial/DHMAD checks | No production change |
| 9 | Separate governance owner | Explicit physical telemetry and model activation approvals after deployment | Both remain disabled by default |

The contract owner should review proposed ADRs 0012–0014 without treating this runbook as their
acceptance. A new implementation or green software test cannot substitute for physical, independent
data, privacy, security, or production authorization evidence.
