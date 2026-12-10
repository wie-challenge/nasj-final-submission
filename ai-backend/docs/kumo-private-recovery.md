# K08 private research backup and isolated restoration

K08 extends the local MLflow recovery tooling for the Kumo research integration.
The existing M03 backup script stops and restarts its Compose service. K08 uses
a read-only capture instead, and reuses the M03 store snapshot comparison on
the isolated copy. The original service, database, artifact volume, and frozen
research stores are outside the restoration destination.

## Scope and source layout

The backup keeps the complete frozen K02 package and receipt, the K04 descriptor,
the K05 decision, and the complete MLflow database and associated artifact
volume. Immutable metadata is preserved byte-for-byte. K07's evidence view is
regenerated. Idle importer lock files and transient stages do not contain
reconciliation data. The K03 run and batch completion metadata is in MLflow and
is recovered with it. Credentials, Desktop directories, signing keys, production
databases, and unrelated home or source files are outside the copy scope.

The live service is MLflow 3.18.0 on `127.0.0.1:5000`, with local Docker volumes
`nasj-mlflow_mlflow-db` and `nasj-mlflow_mlflow-artifacts`. SQLite reported DELETE
journal mode and Alembic revision `f4a9b2c7d1e6`. The original artifact locations
use `mlflow-artifacts:/`; both model version sources use `runs:/`. The recovery
manifest records the source image ID, live startup and infrastructure digest,
dependency lock identity, database schema digest, Git HEAD, and actual recovery
source fingerprint.

## Consistency and integrity

A short-lived helper runs with network disabled and both live volumes mounted
read-only. It starts recursive Linux inotify watches, records SQLite's
`data_version` on an independent read-only connection, and checks the complete
logical SQLite table inventory. It takes the SQLite copy with the supported
online backup API, including committed WAL content when present, and creates a
standalone DELETE-mode destination database. Both the source and snapshot run
`PRAGMA integrity_check`.

The same observation interval covers the artifact inventory, copy, and
post-copy inventory check. MLflow 3.18.0 publishes local artifact uploads via
atomic rename. The helper rejects staging upload files, active runs, any
artifact mutation or inotify queue overflow, any SQLite commit detected by
`data_version`, file/hash changes, missing model sources, and sensitive
service tables with unexpected records. The accepted capture requires an
overlapping interval of unchanged committed SQLite and published artifact
state. The source inventory is also compared across preflight and capture.
This mechanism relies on local SQLite and filesystem observation. Importer
locks are not global MLflow writer locks. Retry when writers are idle if
the capture fails closed.

The owner-only backup directory contains `research/`, `mlflow/mlflow.db`,
`mlflow/artifacts/`, `backup-manifest.json`, and `COMPLETE`. Staging and final
publication share one filesystem. Files and directories are synced before
renaming the staged tree into its unique completed backup directory. Backup
identity hashes the canonical manifest fields excluding the identity field.
`COMPLETE` holds the manifest file hash. For recovery, supply the expected
manifest SHA-256 obtained from a trusted record. The manifest is an integrity
record and carries no signing approval.

Backup verification rejects missing or extra files and directories, duplicate
or unsafe paths, symbolic links, invalid schema, incomplete stages, modified
sizes or hashes, and inconsistent SQLite or registry references. Failed
operations clean their owned staging directory. A retry under the destination
lock can reclaim an identified interrupted stage. Completed copies are never
overwritten or automatically pruned.

## Restore and artifact isolation

Restore creates a separate private directory from the complete manifest and
verifies the raw copied files before publication. It boots the already installed
source MLflow image on a verified unused loopback port. The temporary container
has one restored storage bind mount. It mounts neither original volume nor the
backup. SQLite and its artifact proxy resolve against that mount. No URI remapping
is needed. The command stops only the temporary container it started, including
on verification failure. The restored files remain private for a repeat drill
or independently authorized cleanup.

The verifier compares all SQLite tables, columns, and row digests, including
timestamps and metric histories. It checks all experiments, run count,
registry versions, source references and alias resolution through the isolated
API. It downloads and hashes every file through the isolated artifact proxy,
including files that have no ordinary run artifact listing. It then runs
K02–K07 verification explicitly against restored paths and the restored URI.
No runs, versions, aliases, approvals, or trust records are recreated.

## Commands

Run from the feature worktree.

```sh
root="$HOME/.local/share/nasj/research/kumo"
restore_dir="$root/restores/k08-local"
backup_root="$root/backups"
restore_uri=http://127.0.0.1:5548

uv run --extra wellness --extra mlops python -m nasj_ai.mlops.kumo_recovery plan \
  --backup-dir "$backup_root" --restore-dir "$restore_dir" --source-uri http://127.0.0.1:5000
uv run --extra wellness --extra mlops python -m nasj_ai.mlops.kumo_recovery backup \
  --backup-dir "$backup_root" --restore-dir "$restore_dir" --source-uri http://127.0.0.1:5000

# Use the actual identifier and manifest hash returned by backup.
backup_dir="$backup_root/<backup-identity>"
manifest_sha="<manifest-sha256>"
uv run --extra wellness --extra mlops python -m nasj_ai.mlops.kumo_recovery verify \
  --backup-dir "$backup_dir" --expected-manifest-sha256 "$manifest_sha"
uv run --extra wellness --extra mlops python -m nasj_ai.mlops.kumo_recovery restore \
  --backup-dir "$backup_dir" --expected-manifest-sha256 "$manifest_sha" \
  --restore-dir "$restore_dir" --restored-uri "$restore_uri"
uv run --extra wellness --extra mlops python -m nasj_ai.mlops.kumo_recovery verify-restored \
  --backup-dir "$backup_dir" --expected-manifest-sha256 "$manifest_sha" \
  --restore-dir "$restore_dir" --restored-uri "$restore_uri"
```

`backup --dry-run` performs the same read-only preflight as `plan`.
`restore --dry-run` verifies the backup and estimates space without starting
a service or publishing files. `status` verifies a completed backup.
The CLI emits JSON with exit code 0 for success, 2 for command usage errors,
3 for invalid or inconsistent evidence, 4 for unsafe isolation, 5 for disk
capacity failure, and 6 for operational failures.

M02 and M03 scope is local artifact and MLflow recoverability only. A copy
on the same physical filesystem does not cover independent storage loss or
offsite disaster recovery. Full computational reproduction and actual Kumo
runtime restoration remain separate qualification work.

## Local acceptance on 2026-12-08

The retained backup ID is
`53444e38a0043b4ef7c2401118e33303c9e84eec1dbdd07c6a1fd985b17a198a`.
Manifest SHA-256 is
`2e9e95316d8c4bd0ebda0382f5c8a618d821d248ca583ee904d03f0b783cb4cf`.
Implementation SHA-256 is
`a62a4e5b38490d01d7a6bdb0676585227326b193e02fdbc5f174cffe4daaebed`.

Independent verification matched all 617 payload files and the original
research files. The 1,010,686,759-byte payload used 1,012,477,952 allocated
bytes including backup metadata. The isolated copy used 1,012,264,960
allocated bytes. The repeated full restore verification took 77.868 seconds.
Initial backup and restore elapsed logs were unavailable after the session resumed.

The isolated proxy on port 5548 served all 314 artifact files with matching
hashes. The full SQLite inventory matched across 71 tables, including six
experiments, 78 runs, 3,284 metric history points, 805 parameters, 1,134 tags,
two model versions and two aliases. Restored K02–K07 checks passed. K03 kept
its 20 historical records and 420,781 artifact bytes. The live source identity
and inventory matched the snapshot. The temporary service stopped and port
5548 closed. The verified backup and isolated restored files remain private.

Both Python 3.12 and 3.14 passed 404 tests with five skipped, including 20 K08
tests. Ruff, mypy, contract checks, dependency checks, and builds passed.
