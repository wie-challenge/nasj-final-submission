# Production deployment and recovery

GitHub Actions runs quality, security, integration, browser and build checks. A successful
main build packages the application with its locked dependencies and smoke-tests the extracted
release with disposable PostgreSQL 16. The deployment job uses the same artifact ID and
SHA-256. The server runs the existing systemd services and does not build from source.

GitHub requires the aggregate `required` check on main, including for administrators.
Maintainers can review and merge their own pull requests after CI passes. Force pushes and
deletion are disabled. Keep `PRODUCTION_DEPLOY_ENABLED` unset through qualification. The production
Environment restricts deployment to main and holds the dedicated SSH credentials and endpoint
variables. Verify the digest from the reviewed build before authorizing deployment.

## Server preparation

Verify an off-host Neon PostgreSQL recovery point by restoring it to an isolated PostgreSQL 16
instance. Keep encrypted archive history on the dedicated local backup filesystem. Schedule the cutover after that drill. Preserve the existing database, Nginx, TLS,
systemd units and runtime configuration. Use the verified template in
[deploy.conf.example](../../deploy/deploy.conf.example). Never overwrite existing secrets with
template values.

Install the following files from the reviewed revision as root-owned, mode 0755:

- `scripts/deploy/deploy.sh` at `/usr/local/sbin/nasj-deploy`.
- `scripts/deploy/migration-approval.sh` at `/usr/local/sbin/nasj-migration-approval`.
- `scripts/deploy/extract-release.py` at `/usr/local/libexec/nasj-extract-release.py`.
- `scripts/deploy/ssh-command.sh` at `/usr/local/libexec/nasj-ssh-command`.
- `scripts/deploy/migration-operator-ssh-command.sh` at
  `/usr/local/libexec/nasj-migration-operator-ssh-command`.

Create root-owned `/etc/nasj` mode 0711 and put the root-owned deploy config there at mode
0600. Create root-owned `/etc/nasj/releases`, `/etc/nasj/approvals`, `/var/lib/nasj-deploy`,
`/var/lib/nasj-deploy/logs`, and `/var/lib/nasj-deploy/migration-approvals` at mode 0700.
Create `/srv/nasj-releases` at mode 0755 on the
same filesystem as `/srv`. Copy existing runtime and migration credentials privately
to the configured paths with mode 0640 and separate runtime and migration groups. The runtime
database role needs read access to migration history and must lack schema ownership.

Use a dedicated SSH user and the public half of the Actions key. Keep its authorized keys
in a root-owned path. Prefix the key with
`restrict,command="/usr/local/libexec/nasj-ssh-command"`. Disable password login, TTY and
forwarding for that user in sshd. The only sudo permission is
`nasj-deploy ALL=(root) NOPASSWD: NOSETENV: /usr/local/sbin/nasj-deploy *`, with
`env_reset`. Validate with `visudo -c` and `sshd -t`. Test restricted key behavior and
administrator access before the cutover.

## Adoption and release

Hold the lock at `/var/lib/nasj-deploy/deploy.lock`. Confirm the previous release path,
then stop the worker, API and web. Move the existing real `/srv/nasj` directory to an
unused path under `/srv/nasj-releases` and link `/srv/nasj` to it. Start API and web,
verify local API and web readiness plus public HTTPS readiness, then start and verify
the worker. If adoption fails, restore the original directory path and restart the
original services before proceeding.

Authorize the exact reviewed artifact by writing `sha256:ARTIFACT_SHA256` into
`/etc/nasj/releases/FULL_SHA`. Once the host and governance checks are complete, set
`PRODUCTION_DEPLOY_ENABLED=true` for eligible main runs. For attested retries, check eligibility of the original producing attempt before
reusing an available artifact.

For pending migrations, additionally record
`expand-contract PREVIOUS_FULL_SHA sha256:ARTIFACT_SHA256` in
`/etc/nasj/approvals/FULL_SHA`. Review compatibility with both app versions. Install
a root-owned executable `/etc/nasj/backup-before-migrate` that accepts the candidate SHA
and succeeds only after creating a fresh verified off-host Neon recovery point for that release.
It also verifies the encrypted archive on the dedicated local filesystem. A missing or failed
hook blocks migration even if the local archive succeeded. Deployment never reverses database migrations.

## Deployment log retention

The helper opens a unique root-only log (0600) in
`/var/lib/nasj-deploy/logs` while holding the deployment lock. The state and
log directories must both be root:root 0700; symlinks and writable parents
are rejected. The log path is fixed, so it needs no `deploy.conf` change.
Keep any historical `/var/log/nasj-deploy` logs in place.

Each capture is limited to 1 MiB. The helper blocks new deployments once
the log directory reaches 59 MiB or 1,019 entries, reserving room for the
next attempt within a 64 MiB and 1,024-entry budget. There is no automatic
deletion. If the budget is reached, archive selected historical logs to
protected storage under the deployment lock, verify the archive before
moving any originals, and retry only after review. Never move the lock,
pending marker, or other deployment state into the log directory.

## Recovery

The deploy helper attempts application rollback on restart, readiness or worker failure.
Inspect protected deployment logs in `/var/lib/nasj-deploy/logs` and the three service journals, and verify HTTPS
readiness and worker status. A failed rollback or interrupted switch requires an operator.
Under the deployment lock, inspect `/var/lib/nasj-deploy/pending` for previous and candidate
paths. If there is no pending marker, use the recorded `previous` path and check it
against the live symlink. Confirm the rollback target is under `/srv/nasj-releases`
and compatible with the current schema. Stop the worker, atomically replace the live link
using a temporary symlink beside it, restart API and web, and verify local and public
readiness before starting the worker. Reconcile the current and previous state files and
archive the pending marker only after verification. Investigate migration state separately
when failure occurred during migration.

See [infrastructure qualification](infrastructure-qualification.md) for the audit, Ansible, backup, and cutover procedures.

### Sanctioned production administration

The migration administration path is separate from deployment. The inspection key is restricted
to the root helper's `inspect` operation. The approval key is restricted to `authorize` and is
available only to the `production-migration-approval` Environment. Neither key is the deployment
key. The root helper accepts a bounded release bundle on stdin, verifies its GitHub provenance,
signed artifact binding, run/attempt/artifact identity, and current protected-main eligibility,
then checks the active release and exact pending migration names under the deployment lock. It
will not operate while D5 has a pending transaction. The runtime user runs the schema check and
cannot read the root-only state directory, so the helper unpacks the verified bundle into a hidden
temporary directory under `RELEASE_ROOT` (the same world-traversable place `nasj-deploy` stages
releases) and removes it when it exits, whatever the outcome.

For a candidate with pending migrations, the workflow waits for the protected approval Environment
before connecting with the approval key. The host helper rechecks the active release and pending
migration list, runs the configured backup hook, and requires both root-owned local and off-site
Neon receipts to match the candidate SHA and backup ID. Only then does it durably write the
root-owned `0600` approval and an append-once audit record under
`/var/lib/nasj-deploy/migration-approvals/`. The record binds the candidate SHA, bundle digest,
release run/attempt/artifact, approval workflow run, workflow initiator, migrations, backup receipt,
and backup log digest. GitHub's Environment deployment history records the human reviewer; the
workflow initiator is not presented as the reviewer. The deploy job waits for successful inspection
and, when migrations are pending, successful approval. Only the existing deploy key can activate
the release, after these gates pass.

#### Required GitHub configuration

Before enabling this path, a repository administrator must configure these Environments in
**Settings → Environments**:

1. `production-migration-inspection`: limit deployments to `main`; define environment variables
   `DEPLOY_HOST` and `DEPLOY_PORT`; set secrets `MIGRATION_INSPECT_SSH_KEY` and
   `MIGRATION_INSPECT_KNOWN_HOSTS`.
2. `production-migration-approval`: limit deployments to `main`; define the same `DEPLOY_HOST` and
   `DEPLOY_PORT`; require review by the named production operators; enable **Prevent self-review**
   and **Prevent administrators from bypassing configured protection rules**; set secrets
   `MIGRATION_APPROVAL_SSH_KEY` and `MIGRATION_APPROVAL_KNOWN_HOSTS`.
3. `production-infrastructure`: limit deployments to `main`, require the infrastructure reviewers,
   prevent self-review and administrator bypass, and set secrets `INFRA_SSH_KEY`,
   `INFRA_KNOWN_HOSTS`, and `INFRA_EXTRA_VARS`.

The infrastructure workflow uses `contents:read` and `actions:read`; the migration jobs use only
`actions:read`. The deploy job uses `actions:read`. None receives unrestricted repository write,
administration, or attestation permissions. The separate release job retains the permissions needed
to create attestations. `INFRA_WORKFLOW_ENABLED` must be the repository Actions variable `true` only
after the infrastructure Environment and credentials are configured. If it is unset, plan/apply fails
in a `preflight` job that does not reference the Environment, so the dispatch is never silently
skipped and never auto-creates an unprotected `production-infrastructure` Environment (a job that
names a missing Environment creates it with no protection rules). The deploy workflow continues to
require `PRODUCTION_DEPLOY_ENABLED=true`.

The migration path itself is opt-in. Set the repository Actions variable
`MIGRATION_APPROVAL_FLOW_ENABLED=true` only after every Environment, secret and host identity above
exists and an infrastructure apply has installed the helpers. While it is unset,
`migration-inspection` and `migration-approval` are skipped and `deploy` keeps its original path:
ordinary releases still deploy automatically after CI, and the host still refuses a migration that has
no approval. Once it is set, a failed or skipped inspection blocks the deploy (fail closed), and
inspection requires the backup hook only when a migration is pending. The `deploy` condition uses
`!cancelled()` rather than `always()`, so a cancelled workflow can never start a deployment.

Keep `production-migration-inspection` and `production` free of required reviewers so a release
without migrations needs no human step; only `production-migration-approval` and
`production-infrastructure` carry reviewers. Rollout order: merge the reviewed change, configure the
Environments and secrets, plan and apply infrastructure for that exact commit, verify the new identities
and helpers on the host, and only then set `MIGRATION_APPROVAL_FLOW_ENABLED`. Deploys keep working
throughout.

#### Operator setup commands

Prerequisites: an authorized GitHub repository/environment administrator, named independent
reviewers, production SSH host keys obtained through the trusted operations channel, and a host
configuration change reviewed through the infrastructure workflow. Do not copy private key
material into `INFRA_EXTRA_VARS`; it contains public keys and Ansible configuration only.

Generate distinct Ed25519 keypairs on a trusted operator workstation. Keep the private files there;
publish only their public halves through the infrastructure configuration:

```sh
ssh-keygen -t ed25519 -N '' -f "$HOME/.ssh/nasj-migration-inspect"
ssh-keygen -t ed25519 -N '' -f "$HOME/.ssh/nasj-migration-approve"
awk '{print $1 " " $2}' "$HOME/.ssh/nasj-migration-inspect.pub"
awk '{print $1 " " $2}' "$HOME/.ssh/nasj-migration-approve.pub"
```

Put those two comment-free public key lines in the protected `INFRA_EXTRA_VARS` YAML as
`nasj_migration_inspect_public_key` and `nasj_migration_approve_public_key`, alongside
`nasj_deploy_public_key`, `nasj_recovery_access_verified: true`,
`nasj_install_deploy_ssh: true`, and `nasj_reload_ssh: true`. Preserve all existing reviewed host,
backup, deploy-config and vault inputs in that file. The public keys are installed for separate Unix
users; Ansible adds a forced command, disables forwarding and TTY, and grants each user sudo only
for its single fixed helper operation. The approval identity cannot inspect via sudo or use the
deploy helper. Upload the completed vars file without printing it:

```sh
gh secret set INFRA_EXTRA_VARS --repo wie-challenge/website \
  --env production-infrastructure < /secure/path/infra-extra-vars.yml
```

After creating the Environments and branch/reviewer protections in GitHub Settings, add the private
keys and trusted `known_hosts` pins to the matching Environment secrets. For example:

```sh
gh secret set MIGRATION_INSPECT_SSH_KEY --repo wie-challenge/website \
  --env production-migration-inspection < "$HOME/.ssh/nasj-migration-inspect"
gh secret set MIGRATION_INSPECT_KNOWN_HOSTS --repo wie-challenge/website \
  --env production-migration-inspection < /secure/path/production-known-hosts
gh secret set MIGRATION_APPROVAL_SSH_KEY --repo wie-challenge/website \
  --env production-migration-approval < "$HOME/.ssh/nasj-migration-approve"
gh secret set MIGRATION_APPROVAL_KNOWN_HOSTS --repo wie-challenge/website \
  --env production-migration-approval < /secure/path/production-known-hosts
gh variable set DEPLOY_HOST --repo wie-challenge/website --env production-migration-inspection --body 'HOST_FROM_TRUSTED_OPERATIONS'
gh variable set DEPLOY_PORT --repo wie-challenge/website --env production-migration-inspection --body 'PORT_FROM_TRUSTED_OPERATIONS'
gh variable set DEPLOY_HOST --repo wie-challenge/website --env production-migration-approval --body 'HOST_FROM_TRUSTED_OPERATIONS'
gh variable set DEPLOY_PORT --repo wie-challenge/website --env production-migration-approval --body 'PORT_FROM_TRUSTED_OPERATIONS'
```

The placeholders must be replaced with the already verified production endpoint and port. `known_hosts`
must contain its independently verified host key pin, not a key accepted from an unverified live scan.
Set `INFRA_WORKFLOW_ENABLED=true` only after the environment, reviewer rules, keys, host pin, and
public-key vars are in place:

```sh
gh variable set INFRA_WORKFLOW_ENABLED --repo wie-challenge/website --body true
```

Then run a plan on current `main`. Apply only after reviewing the successful plan for that exact
commit; `plan_run_id` must refer to that successful plan run:

```sh
gh workflow run infrastructure-apply.yml --repo wie-challenge/website --ref main -f operation=plan
gh run list --repo wie-challenge/website --workflow infrastructure-apply.yml --limit 5
gh run view PLAN_RUN_ID --repo wie-challenge/website
gh workflow run infrastructure-apply.yml --repo wie-challenge/website --ref main \
  -f operation=apply -f plan_run_id=PLAN_RUN_ID
```

Expected plan result: audit and Ansible check mode succeed without changing production configuration.
Service verification accepts the legacy services or a complete API, web, and worker set in one
blue-green slot. It also checks PostgreSQL, Nginx, SSH configuration, and public readiness. Expected apply result: GitHub records the required Environment review, Ansible installs
the narrowly restricted keys/helpers, and final host verification succeeds. Stop if audit, check
mode, SSH validation, or reviewer protection is absent. Do not use `sudo` interactively or broaden
the existing deploy sudo rule.

#### Per-release operator results

For each main release with migrations, the `migration-inspection` job summary must show the active
SHA and exact pending names, and the host must report `d5_pending=false` and an installed backup
hook. If there are no migrations, the approval job is skipped and deploy can proceed after the
inspection gate. With migrations, the `migration-approval` job waits for a reviewer and must report
`MIGRATION_APPROVAL_RECORDED` with the fresh run, attempt, artifact, migration list, and backup ID.
The host audit JSON is root-only; retain the GitHub Environment approval history with the run link.
The deploy job remains blocked if any of these checks fails. Do not manually create the approval
file or run a migration command.

After the reviewed change is merged, main push CI creates the release artifact. To inspect its
results:

```sh
gh run list --repo wie-challenge/website --workflow ci.yml --branch main --limit 5
gh run view RUN_ID --repo wie-challenge/website
```

Expected order: `required` and `release` succeed; `migration-inspection` succeeds and shows the
active SHA and migration names; `migration-approval` is either skipped for an empty pending list or
approved and successful for pending migrations; only then may `deploy` run. If a run fails before
the gates are configured, fix the missing setup and rerun the complete workflow so `release`
repackages and attests an artifact under a new run attempt:

```sh
gh run rerun RUN_ID --repo wie-challenge/website
```

The approval helper verifies that new attempt's artifact ID and attestations; never copy the
earlier failed deployment run's digest or artifact ID.

#### Retrying after a failed attempt

An approval is bound to one commit, one bundle digest and one previous active release, and the helper
never overwrites it or its audit record. A new run always produces a new bundle digest, so after a
failed attempt the old approval is stale and the old staged release cannot be reused: `nasj-deploy`
extracts a release before it checks migration authorization, keys the directory by commit only, and
refuses to reuse `RELEASE_ROOT/<sha>` for a different bundle (`DEPLOY_STEP_FAILED` at
`attestation_verification`). With no provenance claim and no D5 pending transaction, hold the
deployment lock (`flock` on `/var/lib/nasj-deploy/deploy.lock`, and release it before the retry) and
move these out of the candidate paths, retaining them rather than deleting: `RELEASE_ROOT/<sha>`,
`/etc/nasj/approvals/<sha>` and `/var/lib/nasj-deploy/migration-approvals/<sha>.json`. Then re-run all
jobs, never only the failed ones, because a failed attempt's artifact is no longer eligible. A new
protected-main commit needs no host change at all. If a provenance claim exists, never touch it; use a
new commit.

### Automatic delivery evidence

For an attested production release, record the protected-main commit, CI run
and attempt, immutable artifact ID and bundle SHA-256. Check the active release
and public readiness before closing the deployment record.

Record the SSH credential preflight result and the previous release target
when qualifying a change to automatic delivery.

The 27 November 2026 production release and its migration backup/postflight
evidence are recorded in [the deployment evidence record](../engineering/evidence/production-deployment-2026-11-27/README.md).

### Attested deployment transaction and retry rules

The installed `nasj-deploy` helper is administrator-managed. A release does not
replace or upgrade the helper before it executes; installing a helper requires a
separate, reviewed host-maintenance action.

The attested flow verifies the release attestation first, then checks release and
migration authorization, schema compatibility, and the required backup. It
revalidates the protected main HEAD, durably writes the D5 transaction, atomically
publishes the provenance claim, and only then starts a migration or activation.
The claim is built in a private temporary directory, its digest is synchronized,
and the completed directory is atomically renamed into place before synchronizing
the claims directory. A published claim is never automatically deleted.

If a legacy run reports `MIGRATION_AUTHORIZATION_REQUIRED`, do not reuse its
artifact digest and do not write the approval file by hand. A failed deploy can
mark its producing attempt failed even though required CI and release passed.
Merge the reviewed workflow/helper change, then use a fresh successful main
run. The inspection and reviewer-gated approval jobs will bind the approval to
that run's artifact and create a fresh verified backup. If a candidate already
has a claim or D5 pending state, stop and follow the recovery table; never
overwrite an approval or remove a provenance claim.

Older helpers could publish the claim before checking migration authorization.
If a failed candidate has a claim and no pending transaction, preserve the claim,
install the reviewed helper through the maintenance procedure below, and use a
new protected-main SHA with an approval for its newly attested bundle.

| Interruption point | Durable evidence | Safe next step |
| --- | --- | --- |
| Before D5 transaction | No pending marker and no claim | Correct the preflight failure. Check the producing attempt's eligibility before reusing its artifact. Attestation, authorization, backup and main HEAD are checked again. |
| After D5 persistence, before claim publication | D5 pending; no published claim | Stop automatic deployment. Use D5 recovery with explicit migration classification and backup comparison. If recovery proves no effect and clears D5, retry only after authorization checks pass. |
| During claim staging, before atomic rename | D5 pending; an unpublished `.claim-*` staging directory may remain | Treat as pending D5 recovery. Staging directories do not authorize a release. Do not delete or promote one manually. |
| During/after atomic claim publication | D5 pending; claim may be absent or complete for the exact digest | Use D5 recovery and inspect the claim. Never remove it. If migration is reconciled as no-effect while the claim remains consumed, issue a newly authorized release SHA for a retry. |
| After claim, before/during migration | D5 `migration_running`; exact claim retained | Explicitly classify as never-started, rolled-back, post-backup writes, partial, or completed. Compare against the release-bound backup; retain D5 on ambiguity. Do not rerun Prisma directly. |
| Migration complete, before activation | D5 `migration_complete`; claim retained | Require explicit `completed_unrecorded` recovery authorization and verify the candidate schema before resuming activation. |
| During blue-green activation | D5 `activating`; claim retained; route and services may be mixed | Run the blue-green recovery guard under the D5 lock. It reconciles a ready candidate or restores the old slot, retaining pending state if any postcondition is ambiguous. |
| Healthy same-SHA delivery | Matching claim, current pointer, release digest, and healthy app/worker | Idempotent no-op. A consumed SHA that is not the exact healthy current release is rejected as replay. |

The recovery tool may clear a transaction only after its evidence-specific checks
and explicit operator classification. A retry with a consumed claim is not
permitted merely because recovery found no migration effect; use a new approved
artifact SHA instead.

### Production helper installation and rollback

Do not assume that a newly merged release updates the running helper. The helper
is outside the application archive. Install it only after review/merge and a
separate production maintenance authorization; do not combine installation with
the next deployment invocation.

For the reviewed helper from this PR, verify the source file against the approved
commit and checksum before connecting to production:

```sh
sha256sum scripts/deploy/deploy.sh
bash -n scripts/deploy/deploy.sh
```

The expected SHA-256 for the reviewed helper source is
`d8d3d36111716859d106059f0ef449ec6f3c018271f4aff84e0822f419f8e41d`. On the
server, a root-authorized operator should acquire
`/var/lib/nasj-deploy/deploy.lock`, confirm there is no
`/var/lib/nasj-deploy/pending`, and verify the currently healthy release and
services. The deployment SSH user cannot perform this installation. The operator
should then:

1. Copy the existing `/usr/local/sbin/nasj-deploy` to a root-only backup outside
   the application release tree; record its SHA-256 and verify it is the known
   installed version (`090bd2c35c294eb5ebb24448833e8fa5e68bd905f0aff69936030995641b6d19`).
2. Copy the reviewed helper to a temporary file in `/usr/local/sbin`, set
   `root:root` ownership and mode `0755`, and verify its checksum equals the
   approved PR source checksum.
3. Run `bash -n` on the staged file, atomically rename it to
   `/usr/local/sbin/nasj-deploy`, then `sync -f /usr/local/sbin`.
4. Verify the installed checksum and `root:root` mode `0755` with `sha256sum`
   and `stat`. Run no deployment as part of installation.

This requires a separately authorized root filesystem write to exactly
`/usr/local/sbin/nasj-deploy`; the SSH deployment user and release transport
credential do not authorize helper installation. It does not require restarting
application services. If verification fails before any deployment starts,
restore the recorded prior helper through a same-directory temporary file and
atomic rename, verify the prior checksum and `root:root` mode `0755`, and leave
the application services untouched. If a deployment has started or D5 state is
pending, do not roll the helper back until an operator has reconciled that
transaction and authorized the helper rollback.
