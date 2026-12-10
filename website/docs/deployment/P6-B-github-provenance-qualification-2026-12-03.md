# P6-B actual GitHub provenance qualification — 2026-12-03

**Result: FAIL — actual GitHub provenance qualification was not completed.**

This result records the authenticated attempt after P6.1 installation and the
accepted AI-P2 evidence. It does not change those earlier results. Production
deployment remains unauthorized.

## Attempt and artifact

- Disposable guest: preserved Ubuntu 24.04.5 QEMU qualification guest, using
  restricted user networking and host-mediated HTTPS CONNECT proxy.
- D5 provenance verifier: unchanged guest verifier SHA-256
  `cb7b36580098a43b82092f941ed525faa61d33ea615bfa40521cecc239207cde`.
- Selected artifact: `production-release-2`, artifact ID `15754670358`, run
  `47144351505`, attempt 2.
- Source: `wie-challenge/website`, `main`, SHA
  `2593906e7a122e4b55ae67f4ebcb4c9b1c79c488`.
- Expected GitHub artifact ZIP digest:
  `sha256:52ab6c12d362b84735bf27ed77b313278e1cc9f05824726052c3cd17e454dcc0`.
- Previously observed artifact expiration: `2026-12-10T17:20:32Z`; it was
  within its validity window at the attempt time. The authenticated metadata
  preflight also checked the artifact ID, name, digest, source branch and SHA,
  and non-expired status before requesting the ZIP.

## Execution result

The credential file metadata check passed: numeric owner/group `0:0` and mode
`0600`. Its contents were not displayed, placed in arguments, or written to
the evidence. The authenticated artifact API returned a redirect to
`productionresultssa8.blob.core.windows.net:443`. The configured proxy allows
only `api.github.com`, `tuf-repo.github.com`,
`tuf-repo-cdn.sigstore.dev`, and `tmaproduction.blob.core.windows.net`, so the
redirect was rejected by the default-deny destination check. The host differs
from the allowed TUF blob hostname. No allowlist expansion or direct network
fallback was attempted.

The runner stopped before downloading any artifact bytes. Therefore the ZIP
digest was not independently computed; the inner release bundle was not
extracted; actual Sigstore/GitHub attestation verification did not run; and
D5 attested blue-green activation, replay verification, and release-pointer
updates were not attempted. Artifact metadata validation is not a substitute
for artifact binding or signature verification. This is a failed qualification
attempt, not a verifier PASS.

## Post-attempt state and cleanup

After the failed attempt, guest checks showed:

- Credential file absent (the runner's exit cleanup removed it).
- D5 pending transaction absent.
- Active route remained blue at
  `/etc/nasj/blue-green/routes/routes.blue.conf`.
- `/srv/nasj` and D5 current pointer remained on legacy release
  `aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa`; current digest remained
  `3c44e44339bd48e1224bc3e7caf7ca4f2ff176912c3fdec9d01895cae7aec684`.
- Blue API, web, singleton worker, and Nginx remained active; green API, web,
  and worker remained inactive.
- Public HTTPS readiness returned HTTP 200.

The disposable guest was powered off, QEMU (including its temporary
`guestfwd` proxy) was stopped, the temporary SSH known-hosts file was removed,
and the qualification lock was released. The proxy source and sanitized
evidence were retained locally for audit; no proxy process remains. The
preserved earlier P6.1 and 103-file P6.2 evidence were not altered.

## Evidence and next action

Sanitized output, runner source, proxy policy, and cleanup record are retained
under the local qualification evidence directory
`.qualification.Do1qD0/p6.2-lifecycle-20261203/evidence/P6.2-continuation-20261203C/`.
The output records only the blocked destination hostname, stage results, and
post-attempt service state; it contains no token or signed redirect URL.

To resume P6-B, an operator must explicitly authorize the additional exact
CONNECT destination `productionresultssa8.blob.core.windows.net:443` for this
isolated qualification, or provide an artifact delivery path that stays
within the existing allowlist. The proxy policy must remain default-deny and
must not allow broad Azure blob domains. After authorization, recheck artifact
expiry and rerun the full actual verification. No credential is currently
installed in the powered-off guest.

## Authorized retry investigation — 2026-12-03

The explicitly authorized retry added only
`productionresultssa8.blob.core.windows.net:443`. QEMU remained
`restrict=on`; no host proxy listener was added. TLS validation succeeded for
all five exact hosts. CONNECT to `example.com:443` and `api.github.com:80`
returned 403. The guest remained ready (HTTP 200) with no D5 pending
transaction.

The selected artifact was available and unexpired through
`2026-12-10T17:20:32Z`. A later actual transfer completed: the 263,721,184-byte
ZIP matched its API SHA-256
`52ab6c12d362b84735bf27ed77b313278e1cc9f05824726052c3cd17e454dcc0`, and the
inner release tar matched SHA-256
`3dbd3204199fd5034096b6f8196a2ac9b9d94d67aac219f7d12e42d707446473`. No
selected-artifact bytes remain because the runner removes its temporary work
area on exit.

The actual D5 verifier then exited 127 at line 46 with `jq: command not
found`. The unchanged verifier sets PATH to `/usr/sbin:/usr/bin:/sbin:/bin`,
while the root-owned, hash-verified jq 1.8.2 binary was at `/usr/local/bin/jq`
(SHA-256
`b1c22172dd303f3be49e935aa56aa48a8b7a46e0bc838b4997d3bb451495870f`). The
isolated guest now has `/usr/bin/jq` as a symlink to that binary; tests using
the verifier's exact PATH find jq 1.8.2. No D5 verifier code changed. The
credential was removed by the runner. Attestation parsing and deployment did
not begin.

The earlier downloader run retained only the exception class `URLError`; its
pre-instrumentation runner did not report the stage, status, or hostname, so
those facts cannot be reconstructed. A local in-process fixture now exercises
valid artifact metadata, the authorized cross-origin Azure redirect, stripped
Authorization/Cookie headers, and a simulated connection reset. It reports
only `stage=artifact_zip_download` and the exception class; no signed URL or
query is logged. A second local success fixture verifies ZIP and raw
64-character SHA manifest handling. The existing workflow-produced local
package at source `873c90a456f67da559a178a67222be123764de49` also passed the
runner's offline ZIP/manifest path. It is not the selected GitHub artifact.

The runner's redirect self-test originally shared the real-run cleanup trap.
It was corrected so self-tests do not touch an installed credential; a dummy
file test confirmed that behavior. The explicit cleanup self-test still
removes a dummy file. A root-owned artifact cache now retains outer and inner
bytes only after both digests pass, allowing recovery from later verifier
failures without another artifact download.

The preserved qualification lock was still held by its existing sentinel
process despite the earlier cleanup note saying it had been released. The
retry reused that already-exclusive lock; it did not start a competing lock
owner. The previous cleanup statement was inaccurate.

At the end of the first retry, actual GitHub attestation and D5 activation had
not run. The subsequent actual verifier and D5 results are recorded in the
section below.

## Actual provenance and D5 gate result — 2026-12-03

After correcting the guest PATH, a subsequent authenticated run succeeded
through actual provenance verification. The unchanged D5 verifier reported
`Verified provenance, signed artifact binding and prerequisite CI` for source
`2593906e7a122e4b55ae67f4ebcb4c9b1c79c488`, run `47144351505`, attempt 2,
artifact `15754670358`. The artifact ZIP digest and inner release digest were
verified as recorded above. The root-owned credential was removed on runner
exit.

D5 verified and extracted the immutable release, then failed closed before
creating a pending transaction. The schema check recorded
`SCHEMA_PENDING count=2`; the required release-specific
`expand-contract <old-sha> sha256:<bundle-digest>` approval file was absent.
D5 therefore did not invoke the migration backup helper, execute a migration,
or activate blue-green. No approval or backup evidence was added. The
provenance/replay claim was durably created before the schema gate and remains
root-owned. The current release pointer and route remain on the original blue
release, public readiness is HTTP 200, the singleton worker remains on blue,
and D5 has no pending transaction.

The verified ZIP, bundle, and manifest are preserved in a root-only
qualification cache inside the disposable guest so the same bytes can be used
for an authorized replay check without downloading again. An actual D5 replay
rejection has not yet been exercised; the replay-only check requires another
authenticated invocation of the unchanged verifier. P6-B is not PASS until
that check and the authorized activation gate are resolved. The existing
missing migration approval is a D5 authorization boundary, not something this
qualification run may create or bypass.

## Replay-only attempt — 2026-12-03

The prepared replay-only command reused the cached ZIP and release bundle;
their expected digests were checked before execution. Actual output was
`DEPLOY_FAILED`, and the expected `PROVENANCE_REPLAY_REJECTED` reason was not
captured. The run created no pending transaction and did not reach migration
or activation. Current and route pointers remained unchanged, public
readiness remained HTTP 200, and the original root-owned replay claim digest
remained present. The credential was removed on exit.

The failure stage is not established from that attempt's captured output. The
replay-only script was revised to run the unchanged verifier as a separate
precheck, then tee the D5 command output while asserting the explicit replay
reason. Its shell syntax and preflight state checks pass. The consumed claim
has not been altered. A new short-lived credential is required to execute
this authenticated check again.

## Replay and fresh-release preflight — 2026-12-03

The deployed D5 control flow was inspected at the installed revision. Under
D5's existing exclusive lock it rejects a pending transaction, verifies the
artifact digest and provenance, and then attempts to create the durable claim
directory keyed by source SHA. For an existing claim, D5 returns
`PROVENANCE_REPLAY_REJECTED` unless that exact release is already the healthy
active release. Immutable release/schema checks, release-specific migration
authorization, backup, and migration occur only after this replay gate. Thus
the expected replay test does not evaluate or bypass migration authorization.
The installed D5 deploy helper SHA-256 was
`01e8daeba2842190372d5e3883cb76ef9a0577896fb96da916a1b3b752409826`; the
unchanged provenance verifier SHA-256 was
`cb7b36580098a43b82092f941ed525faa61d33ea615bfa40521cecc239207cde`.

The cached verified bundle is SHA-256
`3dbd3204199fd5034096b6f8196a2ac9b9d94d67aac219f7d12e42d707446473`. That
digest matches the existing claim's `digest` value. Its source SHA is
`2593906e7a122e4b55ae67f4ebcb4c9b1c79c488`, which is also the claim directory
key. The cached outer ZIP is SHA-256
`52ab6c12d362b84735bf27ed77b313278e1cc9f05824726052c3cd17e454dcc0`.
The root-only cache still contains the ZIP, tarball and checksum manifest.

The unchanged standalone verifier was reviewed: it validates the supplied
bundle, GitHub attestations, artifact binding, current main, and prerequisite
CI. It does not reference or write the D5 replay-claim directory. An actual
standalone invocation was started with the already-installed root-only
credential; the guest process list showed the verifier invoking
`gh attestation verify`. The local command-session output was not drained after
the tool yielded, so its final verifier exit status is not asserted here. The
claim checksum observed before and after remained
`1fcae578cc65c4eac6310bc9f9e8de22bb54201e7e6e856917ea9518747a941f`. The
credential cleanup trap ran and a subsequent guest check confirmed the file
absent. The previously recorded actual provenance PASS remains the accepted
provenance evidence; this extra invocation adds no PASS claim.

Credential-independent tests passed:

- `python3 scripts/deploy/qualification/test_synthetic_attestation.py`:
  valid Ed25519 attestation accepted; invalid signature, changed artifact
  digest, mismatched source and mismatched release identity rejected.
- `python3 scripts/deploy/test-release-provenance.py`: all 35 simulated GitHub
  run, artifact, provenance, signature-binding and prerequisite-CI cases
  passed.
- `bash -n` on the revised replay runner passed. A synthetic deployment
  process emitted `PROVENANCE_REPLAY_REJECTED` on stderr and exited 1; the
  runner's `tee`/`PIPESTATUS[0]` pattern captured exit 1 and both rejection
  and sanitized diagnostic lines. This validates shell capture behavior,
  not actual guest replay rejection.

Unauthenticated GitHub API checks found only artifacts 15754670358
(`production-release-2`) and 15747636072 (`production-release-1`) for the
current source SHA. The current main SHA remains
`2593906e7a122e4b55ae67f4ebcb4c9b1c79c488`, the already-consumed claim key;
both listed artifacts are therefore ineligible for fresh attested activation
under D5's source-SHA replay protection. The selected artifact
15754670358 remains unexpired through `2026-12-10T17:20:32Z`. A new successful
main push and CI release artifact with a new source SHA are required. No
artifact was downloaded again.

The disposable guest remains healthy with public readiness `ready`, blue
routing and singleton blue worker, no pending D5 transaction, and unchanged
current pointer. The migration configuration file referenced by
`MIGRATION_ENV` (`/etc/nasj/blue-green/migration.env`) is absent. No matching
approval exists for the consumed source SHA. D5 requires an approval file at
`/etc/nasj/approvals/<new-source-sha>` whose exact content is
`expand-contract <old-source-sha> sha256:<verified-bundle-digest>`; this must
be reviewed and authorized for the new artifact, and must not be created for
the already-consumed SHA. The backup helper is configured for the isolated
database `nasj_p6_3_migration`; its archive destination is a separate ext4
mount with `nodev,nosuid,noexec`, and both encryption key files are root:root
0600. The helper creates an encrypted archive, restores and verifies it before
publishing, and defaults the optional Neon path off. No backup or migration
was run during this preflight.

No credential installation is requested now. One authenticated replay run
and fresh activation cannot be combined safely until a new eligible artifact
exists, the migration environment is correctly prepared against the isolated
database, and the new artifact's migration requirements and approval are
reviewed. At that point, one short-lived qualification credential can be
installed for the explicit replay runner and authenticated artifact
verification/activation, with its mandatory cleanup trap enabled. Production
remains untouched; P6-B is still incomplete.
