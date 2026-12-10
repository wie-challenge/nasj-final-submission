# CI/CD pipeline review: 3 December 2026

A review of the GitHub Actions pipeline on `main` at `981295a`, using the run history,
failed-job logs, open pull requests and branch-protection settings.

## Current state

- `main` is green. The last `CI and production` run (27 November, `981295a`) passed every job,
  including `release` and `deploy`.
- Branch protection on `main` requires the `required` check with strict (up-to-date) branches.
  Every mandatory job gates merging.
- **Every new pull request currently fails** on `checks / audit` (problem 1). `main` will fail the
  next time it runs the audit: on the next push, or the Monday scheduled scan.

## Problems and fixes

Ordered by priority. "Owner" is left for the team to fill in.

| # | Problem | Impact | Fix | Status |
|---|---------|--------|-----|--------|
| 1 | Critical advisory in `cross-spawn` 7.0.6 | Blocks every PR | Merge PR #285 | PR open, green |
| 2 | Override pins `nodemailer` 10.0.12 (5 moderate advisories) | Vulnerable mail parsing | Merge PR #285 | PR open, green |
| 3 | Deploys with migrations always fail the automated run | Red `main` run on each schema change | Approve migrations before the run | To decide |
| 4 | Stale Dependabot PRs #253 and #281 are red | Dependency and action updates pile up | Rebase both | To do |
| 5 | Extra gitleaks scan in `infrastructure-ci.yml` disagrees with the gated scan | False failures, duplicate work | Remove it | Fixed in `ci/pipeline-cleanups` |
| 6 | Every PR push runs `checks.yml` twice | Doubles CI time on PRs | Drop the `push` trigger | Fixed in `ci/pipeline-cleanups` |
| 7 | DHMAD sandbox workflow cannot run and can pass while testing nothing | No real sandbox signal | Fix branch filter, `tsx`, and skip behaviour | Fixed in `ci/pipeline-cleanups` |
| 8 | Node version unpinned in two jobs | Jobs can run different Node versions | Pin `24.20.0` | Fixed in `ci/pipeline-cleanups` |
| 9 | Dependabot security updates are off | Transitive advisories need manual fixes | Enable in repo settings | To do |

### 1. Critical `cross-spawn` advisory blocks every PR

**Evidence.** The latest runs of `feat/nasj-ai-pilot` (#270) and
`feat/nasj-deployment-availability` (#284) failed only on
`pnpm audit --audit-level=high`. Running `pnpm audit` on `main` locally reports:

- `cross-spawn >=7.0.0 <7.1.0`, **critical**,
  [GHSA-ghv9-86vm-4v8m](https://github.com/advisories/GHSA-ghv9-86vm-4v8m) (command injection on
  Windows). It is pulled in through
  `prisma > @prisma/dev > foreground-child > cross-spawn`; the patched 7.1.0 was published
  28 November.

The code did not change: the advisory appeared after `main` last ran.

**Fix.** PR #285 (`security/nasj-cross-spawn`) moves the lockfile to `cross-spawn` 7.1.2. All of
its checks pass and it merges cleanly. Review and merge it first, then rebase #270 and #284.

### 2. An override pins a vulnerable `nodemailer`

**Evidence.** `pnpm-workspace.yaml` sets `'smtp-server>nodemailer': 10.0.12`. That version now has
5 moderate advisories, fixed in 10.1.4 and later. They are below the `high` audit threshold, so CI
stays green. The API itself already uses 10.2.1.

**Fix.** Also in PR #285: it removes the override and moves `smtp-server` to 3.21.8, which brings
`nodemailer` 10.6.2.

### 3. Releases with migrations always fail the automated deploy

**Evidence.**

- Run [45702554469](https://github.com/wie-challenge/website/actions/runs/45702554469)
  (25 November, `d4fa574`): `SSH_PRIVATE_KEY` and `SSH_KNOWN_HOSTS` were empty, so the deploy failed
  with `Host key verification failed`. **Already fixed** by #266: the deploy now uses
  `production` environment secrets and checks them before connecting.
- Run [46069894632](https://github.com/wie-challenge/website/actions/runs/46069894632)
  (27 November, `3df19d9`): the server returned `DEPLOY_FAILED`. The deployment record
  (`docs/engineering/evidence/production-deployment-2026-11-27/README.md`) explains that the release
  had two pending migrations and no per-release migration approval on the server, so the helper
  stopped before backup and migration, as designed. The same artifact was then deployed
  manually, because the automated provenance claim for that commit had already been used up.

**Impact.** Any merge that adds a Prisma migration will fail its `deploy` job and need a manual
deployment, and the `main` run stays red even though production ends up correct.

**Fix: decide one of these.**

- **A. Record the approval before merging (keeps the current design).** Add a step to the
  release checklist: before merging a PR with a migration, an operator records the
  `expand-contract` approval for the expected migrations on the server. The automated deploy then
  passes. This changes no code, but a release order is needed because the artifact digest is only
  known after `release` runs. Check whether the approval can be keyed on the migration names
  instead.
- **B. Move the approval into GitHub.** Add a `migration-approval` environment with required
  reviewers. A job that runs only when the release contains new migrations waits for approval and
  passes it to the server with the deploy command. The approval becomes visible in the PR history,
  and the run stays green.

Option B is the better long-term design. Option A is enough for the demo period.

### 4. Stale Dependabot PRs are red

- **#281** (`actions/attest` 4.2.2, `pnpm/action-setup` 6.1.1): `infrastructure / validate` failed
  with `leaks found: 2` (see problem 5). Current PRs pass this job.
- **#253** (17 npm minor and patch updates): `checks / quality` failed in
  `scripts/deploy/test-delivery-workflow.py` (`archive.zip: FAILED`, a checksum mismatch in the
  deploy-step test). It was last run on 26 November, before later changes to the deploy workflow
  and its tests.

**Fix.** Comment `@dependabot rebase` on both PRs. If #253 still fails after the rebase, check
which package in the group breaks the delivery test and split it out.

### 5. A second gitleaks scan disagrees with the gated scan

**Evidence.** On #281, `checks / secrets-new` scanned 84 commits and found nothing. In the same run,
the gitleaks step in `infrastructure-ci.yml` scanned 102 commits and failed with 2 findings. The
extra scan uses gitleaks' default history range, which includes every fetched branch, not just
the PR. It also skips `scripts/ci/gate.sh`, so its result is not reported like the others.

**Fix.** Remove the "Scan tracked history for secrets" step from `infrastructure-ci.yml`.
`checks / secrets-new` (every PR) and `scheduled.yml / secrets-history` (weekly) already cover
secret scanning.

### 6. Every PR push runs the checks twice

**Evidence.** `checks.yml` runs on `push` to every branch except `main`, and `ci.yml` calls it
again on `pull_request`. The run history shows `Checks` and `CI and production` in pairs for each
push to a PR branch.

**Fix.** Remove `push: branches-ignore: [main]` from `checks.yml` so it runs only as part of
`ci.yml`. Branches without a PR then get no CI. If the team wants CI on those, open a draft PR.

### 7. The DHMAD sandbox workflow cannot run, and can pass while testing nothing

**Evidence.** In `dhmad-sandbox-qualification.yml`:

- The job only runs from `feat/dhmad-sandbox-integration` or `staging/*`. The feature branch was
  merged in #282, so the workflow can only run from a `staging/*` branch.
- The preflight calls `tsx` directly. `pnpm install` does not put `node_modules/.bin` on `PATH`,
  so the step would fail with `tsx: command not found` once credentials are present.
- When `DHMAD_SANDBOX_API_KEY` is missing, the step prints `BLOCKED_CREDENTIALS` and exits `0`, so
  the run is green without testing anything.

**Fix.** Allow `main` in the branch condition. Use `pnpm exec tsx`. Make a missing credential exit
non-zero, or print a `::warning::` and mark the job skipped, so nobody reads it as a pass.

### 8. The Node version is not pinned everywhere

**Evidence.** `checks.yml` (`quality`, `audit`) and `scheduled.yml` (`audit`) use
`node-version: '24'`; every other job uses `'24.20.0'`, the version the release is built with.

**Fix.** Pin `'24.20.0'` in those three places.

### 9. Dependabot security updates are off

**Evidence.** `GET /repos/wie-challenge/website/automated-security-fixes` returns
`{"enabled": false}`. Weekly version updates (`dependabot.yml`) only bump direct dependencies, so
transitive advisories such as `cross-spawn` need a manual PR like #285.

**Fix.** A repo admin enables **Settings → Code security → Dependabot security updates**.
Dependabot then opens a PR as soon as an advisory affects the lockfile, including transitive
packages.

## Order of work

1. Review and merge **#285**, then rebase #270, #284 and #286 on `main`.
2. Comment `@dependabot rebase` on **#253** and **#281**.
3. One PR for the workflow cleanups: problems 5, 6, 7 and 8. Validate it locally with
   `actionlint` and `zizmor`, then let CI run it.
4. A repo admin enables Dependabot security updates (problem 9).
5. The team decides between option A and option B for migration approvals (problem 3) before the
   next schema change.

## How to check

- Audit: `pnpm audit --audit-level=high` should report no high or critical advisories.
- Workflows: the `checks / workflow-lint` job runs `actionlint` and `zizmor --min-severity=high` on
  every PR.
- Runs: `gh run list --branch <branch>`, and `gh run view <id> --log-failed` for the failing step.
