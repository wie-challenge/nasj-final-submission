# Disposable deployment execution, 4 December 2026

Production delivery was not changed. `origin/main` remains
`2593906e7a122e4b55ae67f4ebcb4c9b1c79c488`. `PRODUCTION_DEPLOY_ENABLED` remains
`true`. PR #286 was not merged.

## Helper integrity

Guest 22233's installed blue-green package already matched reviewed revision
`ae8179dc13fb237fa6f1b428a241883169dc2373`. The Stage C pin still expected
`deploy.sh` from `af360fecbfece405a3f9d9276a9ff71063cc5a24`. Re-running
`infrastructure/production/blue-green/install.sh` committed an identical
inventory. The activation pin is now
`090bd2c35c294eb5ebb24448833e8fa5e68bd905f0aff69936030995641b6d19`. Guest
22232's helper and replay claim were not modified.

## Packaged release

`package-release.sh` produced source `d3a3cb7efac69c38b24e9f6a7eaaeb948ed7b363`,
protocol `nasj-app-worker-v1`, bundle
`c577c2b6a9a91e4dd10a758958cad33d43d3d4e86a837ed50f12ba4a50ed6f1c`.
Workstation smoke started the packaged API, web, and worker after migrations.
Guest 22234 activated that release on green from compatible baseline
`1d3686c4cc6d8e6b0ad0524b52709e515c176429`. The forty-six packaged migration
checksums matched database `nasj_package_qualification`, so no migration ran.
Missing, invalid, and incompatible protocol copies were rejected with
`WORKER_PROTOCOL_UNPROVEN` and did not change the active release.

## Synthetic replay

Guest 22234 had no provenance-claims directory. After creating that root-owned
`0700` directory, a synthetic attested deploy consumed a claim and the next
attempt returned `PROVENANCE_REPLAY_REJECTED`. This is not GitHub provenance.
The synthetic token and `gh` shim were removed. The official Stage C preflight
still stops on guest 22233 because its active fixture release has no
`worker_protocol`.

## Hosted CI

Run `47325062866` failed `pnpm audit` on `cross-spawn` at
`3037b3969c28afcdab70eb876f43a06ed602472e`. Later run `47328026794` at
`ae8179dc13fb237fa6f1b428a241883169dc2373` succeeded, including the required
aggregate, with release and deploy skipped. Integrated runs `47327660931` and
`47327652083` at `d3a3cb7efac69c38b24e9f6a7eaaeb948ed7b363` did the same.

Evidence checksums are in
`.qualification.Do1qD0/p6.2-lifecycle-20261203/evidence/execution-20261204.sha256`.
