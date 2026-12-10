#!/usr/bin/env python3
"""Reconcile an interrupted blue-green activation inside D5's transaction."""
from __future__ import annotations

import argparse
import hashlib
import fcntl
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import parse_qs, unquote, urlsplit
from pathlib import Path

SHA = re.compile(r"^[0-9a-f]{40}$")
DIGEST = re.compile(r"^[0-9a-f]{64}$")
BLUE_GREEN_PHASES = {
    "activating", "activation_preparing", "candidate_starting",
    "candidate_ready_check", "route_validation", "route_switching",
    "traffic_switched", "drain_complete", "drain_expired",
    "worker_stopping", "worker_stopped", "worker_handover_complete",
    "old_slot_retiring", "activation_complete", "adapter_rolled_back",
    "recovery_rolled_back",
}
MIGRATION_PHASES = {
    "migration_running",
    "migration_complete",
    "migration_reconciled_no_effect",
    "migration_reconciled_partial",
}
MIGRATION_OBSERVATIONS = (
    "never_started",
    "transaction_rolled_back",
    "post_backup_app_writes",
    "partial_applied",
    "completed_unrecorded",
)


class RecoveryError(RuntimeError):
    pass


def run(argv: list[str], check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(argv, text=True, capture_output=True, timeout=30)
    if check and result.returncode:
        raise RecoveryError(f"{argv[0]} failed: {(result.stderr or result.stdout).strip()[-250:]}")
    return result


def atomic_write(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        dfd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def secure_file(path: Path, owner_uid: int, mode_mask: int = 0o077) -> None:
    st = path.lstat()
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise RecoveryError(f"unsafe D5 state file: {path}")
    if st.st_uid != owner_uid or stat.S_IMODE(st.st_mode) & mode_mask:
        raise RecoveryError(f"unsafe D5 state ownership or permissions: {path}")


def secure_directory(path: Path, owner_uid: int, mode_mask: int = 0o022) -> None:
    st = path.lstat()
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise RecoveryError(f"unsafe D5 directory: {path}")
    if st.st_uid != owner_uid or stat.S_IMODE(st.st_mode) & mode_mask:
        raise RecoveryError(f"unsafe D5 directory ownership or permissions: {path}")


def proc_start_ticks(pid: int) -> int | None:
    try:
        tail = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return int(tail[19])
    except (OSError, ValueError, IndexError):
        return None


def read_pending(path: Path, owner_uid: int) -> tuple[str, str, dict[str, str]]:
    secure_file(path, owner_uid, 0o077)
    lines = path.read_text().splitlines()
    if len(lines) < 6 or not lines[0].startswith("/") or not lines[1].startswith("/"):
        raise RecoveryError("malformed D5 pending transaction")
    fields: dict[str, str] = {}
    for line in lines[2:]:
        if "=" not in line:
            raise RecoveryError("malformed D5 pending field")
        key, value = line.split("=", 1)
        if not key or key in fields:
            raise RecoveryError("duplicate or empty D5 pending field")
        fields[key] = value
    strategy = fields.get("strategy")
    phase = fields.get("phase")
    if strategy not in {"native", "blue-green"}:
        raise RecoveryError("pending D5 transaction has an unknown strategy; operator recovery required")
    if not SHA.fullmatch(fields.get("sha", "")) or not re.fullmatch(r"sha256:[0-9a-f]{64}", fields.get("digest", "")):
        raise RecoveryError("invalid D5 pending release identity")
    if phase not in BLUE_GREEN_PHASES | MIGRATION_PHASES | LIFECYCLE_PHASES:
        raise RecoveryError("unknown persisted activation phase; failing closed")
    if fields.get("migration") not in {"unchanged", "approved_expand_contract"}:
        raise RecoveryError("D5 migration state is absent or unresolved; failing closed")
    if fields.get("migration") == "approved_expand_contract" and fields.get("backup_verified") != "true":
        raise RecoveryError("approved migration has no verified backup evidence")
    if phase in {"migration_running", "migration_complete"}:
        if fields.get("migration") != "approved_expand_contract" or fields.get("backup_verified") != "true":
            raise RecoveryError("interrupted migration lacks authorized backup evidence; failing closed")
        approval = fields.get("migration_approval", "")
        if not re.fullmatch(rf"expand-contract (?:bootstrap|[0-9a-f]{{40}}) sha256:{fields['digest'][7:]}", approval):
            raise RecoveryError("interrupted migration authorization does not bind its release identities")
    return lines[0], lines[1], fields


def migration_env(path: Path, owner_uid: int) -> dict[str, str]:
    secure_file(path, owner_uid, 0o037)
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise RecoveryError("migration environment file is malformed")
        key, value = line.split("=", 1)
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", key) or key in values:
            raise RecoveryError("migration environment key is invalid or duplicated")
        values[key] = value.strip().strip("\"'")
    return values


def pg_environment(database_url: str, scratch: Path) -> dict[str, str]:
    parsed = urlsplit(database_url)
    query = parse_qs(parsed.query, strict_parsing=False)
    host = parsed.hostname or (query.get("host", [""])[0])
    if parsed.scheme not in {"postgres", "postgresql"} or not host or not parsed.path.strip("/"):
        raise RecoveryError("migration database URL is not a PostgreSQL URL")
    if host.startswith("/") and ("\n" in host or "\x00" in host):
        raise RecoveryError("migration PostgreSQL socket path is invalid")
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
    env.update({
        "PGHOST": host,
        "PGPORT": str(parsed.port or 5432),
        "PGDATABASE": unquote(parsed.path.lstrip("/")),
        "PGUSER": unquote(parsed.username or ""),
    })
    for key, pgkey in (("sslmode", "PGSSLMODE"), ("sslrootcert", "PGSSLROOTCERT"),
                       ("connect_timeout", "PGCONNECT_TIMEOUT"), ("application_name", "PGAPPNAME")):
        if key in query:
            env[pgkey] = query[key][0]
    if parsed.password is not None:
        def pgpass_escape(value: str) -> str:
            return value.replace("\\", "\\\\").replace(":", "\\:")
        passfile = scratch / "pgpass"
        passfile.write_text(":".join((
            pgpass_escape(parsed.hostname), pgpass_escape(env["PGPORT"]),
            pgpass_escape(env["PGDATABASE"]), pgpass_escape(env["PGUSER"]),
            pgpass_escape(unquote(parsed.password)),
        )) + "\n")
        os.chmod(passfile, 0o600)
        env["PGPASSFILE"] = str(passfile)
    return env


def normalized_dump_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for line in stream:
            if re.match(rb"^\\(un)?restrict\s", line):
                continue
            digest.update(line)
    return digest.hexdigest()


def run_dump(argv: list[str], env: dict[str, str], output: Path, timeout: int) -> None:
    with output.open("wb") as stream:
        try:
            result = subprocess.run(argv, env=env, stdout=stream, stderr=subprocess.DEVNULL,
                                    timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            raise RecoveryError("database comparison dump exceeded its bound") from exc
    if result.returncode:
        raise RecoveryError("database comparison dump failed; pending transaction retained")


def pg_dump_for_server(env: dict[str, str]) -> str:
    psql = ["psql", "-XAt", "-c", "SHOW server_version_num"]
    if env.get("PGHOST", "").startswith("/") and env.get("PGUSER") == "postgres":
        psql = ["runuser", "-u", "postgres", "--", *psql]
    version = subprocess.run(psql,
                             env=env, text=True, capture_output=True, timeout=30, check=False)
    if version.returncode or not version.stdout.strip().isdigit():
        raise RecoveryError("could not identify PostgreSQL server major for migration comparison")
    major = int(version.stdout.strip()) // 10000
    server_client = Path(f"/usr/lib/postgresql/{major}/bin/pg_dump")
    if server_client.is_file() and os.access(server_client, os.X_OK):
        return str(server_client)
    # On minimal installations only the postgresql-common wrapper may exist.
    wrapper = shutil.which("pg_dump", path=env.get("PATH"))
    if not wrapper:
        raise RecoveryError("pg_dump client is unavailable for backup comparison")
    return wrapper


def release_bound_backup(config: dict, fields: dict[str, str], owner_uid: int) -> tuple[dict, Path]:
    latest = Path(config.get("backup_latest", "/var/lib/nasj-backup/latest"))
    secure_file(latest, owner_uid, 0o077)
    try:
        manifest = json.loads(latest.read_text())
    except (json.JSONDecodeError, OSError) as exc:
        raise RecoveryError("release-bound backup manifest is invalid") from exc
    if manifest.get("release") != fields.get("sha") or manifest.get("location") != "same-vps":
        raise RecoveryError("latest verified backup is not bound to the pending release")
    if not re.fullmatch(r"[0-9a-f]{64}", str(manifest.get("sha256", ""))):
        raise RecoveryError("release-bound backup digest is malformed")
    key = manifest.get("key")
    if not isinstance(key, str) or key.startswith("/") or ".." in Path(key).parts or not key.endswith(".dump.age"):
        raise RecoveryError("release-bound backup archive path is unsafe")
    root = Path(config.get("backup_archive_root", "/srv/nasj-backups/archives"))
    secure_directory(root, owner_uid)
    archive = root / key
    if archive.parent.resolve() != root.resolve() / Path(key).parent:
        raise RecoveryError("backup archive escapes its configured root")
    secure_file(archive, owner_uid, 0o077)
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != manifest["sha256"]:
        raise RecoveryError("release-bound backup archive digest does not match its manifest")
    return manifest, archive


def compare_database_with_backup(config: dict, fields: dict[str, str], owner_uid: int) -> dict[str, str]:
    if config.get("migration_recovery_enabled") is not True:
        raise RecoveryError("D5 migration reconciliation is disabled in root configuration")
    deploy_conf = read_deploy_conf(config, owner_uid)
    env_file = Path(deploy_conf.get("MIGRATION_ENV") or config.get("migration_env", "/etc/nasj/bluegreen/migration.env"))
    values = migration_env(env_file, owner_uid)
    database_url = values.get("MIGRATION_DATABASE_URL") or values.get("DATABASE_URL")
    if not database_url:
        raise RecoveryError("migration database URL is missing from root configuration")
    backup_config = Path(config.get("backup_config", "/etc/nasj/backup.conf"))
    secure_file(backup_config, owner_uid, 0o077)
    backup_values: dict[str, str] = {}
    for line in backup_config.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            backup_values[key.strip()] = value.strip().strip("\"'")
    parsed = urlsplit(database_url)
    if unquote(parsed.path.lstrip("/")) != backup_values.get("BACKUP_DATABASE"):
        raise RecoveryError("migration and backup helpers target different database identities")
    manifest, archive = release_bound_backup(config, fields, owner_uid)
    identity = Path(config.get("backup_identity", "/etc/nasj/backup.identity"))
    secure_file(identity, owner_uid, 0o077)
    state = Path(config["d5_state_dir"])
    with tempfile.TemporaryDirectory(prefix="migration-reconcile.", dir=state) as directory:
        scratch = Path(directory)
        os.chmod(scratch, 0o700)
        pg_env = pg_environment(database_url, scratch)
        # Debian's pg_wrapper can select different client majors for root and
        # postgres. Pin both dumps to the server's matching major so version-
        # specific SET statements cannot masquerade as schema or data drift.
        pg_dump_bin = pg_dump_for_server(pg_env)
        local_socket_postgres = pg_env.get("PGHOST", "").startswith("/") and pg_env.get("PGUSER") == "postgres"
        current_dump_prefix = ["runuser", "-u", "postgres", "--", pg_dump_bin] if local_socket_postgres else [pg_dump_bin]
        compare_name = f"nasj_rec_{os.getpid()}_{secrets.token_hex(4)}"
        timeout = int(config.get("migration_compare_timeout", 300))
        created = False
        try:
            create = subprocess.run(["runuser", "-u", "postgres", "--", "createdb", compare_name],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=30, check=False)
            if create.returncode:
                raise RecoveryError("could not create isolated backup comparison database")
            created = True
            decrypt = subprocess.Popen(["age", "-d", "-i", str(identity), str(archive)],
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            assert decrypt.stdout is not None
            restore = subprocess.Popen(["runuser", "-u", "postgres", "--", "pg_restore",
                                        "--exit-on-error", "--no-owner", "--no-acl",
                                        "--single-transaction", f"--dbname={compare_name}"],
                                       stdin=decrypt.stdout, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
            decrypt.stdout.close()
            try:
                restore_status = restore.wait(timeout=timeout)
                decrypt_status = decrypt.wait(timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                restore.kill()
                decrypt.kill()
                raise RecoveryError("release-bound backup restore comparison exceeded its bound") from exc
            if restore_status or decrypt_status:
                raise RecoveryError("release-bound encrypted backup failed restore verification")
            current_schema, backup_schema = scratch / "current.schema", scratch / "backup.schema"
            current_data, backup_data = scratch / "current.data", scratch / "backup.data"
            run_dump([*current_dump_prefix, "--no-owner", "--no-acl", "--format=plain", "--schema-only"],
                     pg_env, current_schema, timeout)
            local_env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
            run_dump(["runuser", "-u", "postgres", "--", pg_dump_bin, "--no-owner", "--no-acl",
                      "--format=plain", "--schema-only", f"--dbname={compare_name}"],
                     local_env, backup_schema, timeout)
            run_dump([*current_dump_prefix, "--no-owner", "--no-acl", "--format=plain", "--data-only"],
                     pg_env, current_data, timeout)
            run_dump(["runuser", "-u", "postgres", "--", pg_dump_bin, "--no-owner", "--no-acl",
                      "--format=plain", "--data-only", f"--dbname={compare_name}"],
                     local_env, backup_data, timeout)
            live_schema_hash, backup_schema_hash = normalized_dump_hash(current_schema), normalized_dump_hash(backup_schema)
            live_data_hash, backup_data_hash = normalized_dump_hash(current_data), normalized_dump_hash(backup_data)
            if live_schema_hash != backup_schema_hash or live_data_hash != backup_data_hash:
                return {"database_state": "changed_since_verified_backup", "backup_id": str(manifest["id"]),
                        "backup_digest": str(manifest["sha256"]), "schema_live": live_schema_hash,
                        "schema_backup": backup_schema_hash, "data_live": live_data_hash,
                        "data_backup": backup_data_hash}
            return {"database_state": "identical_to_verified_backup", "backup_id": str(manifest["id"]),
                    "backup_digest": str(manifest["sha256"]), "schema_live": live_schema_hash,
                    "schema_backup": backup_schema_hash, "data_live": live_data_hash,
                    "data_backup": backup_data_hash}
        finally:
            if created:
                subprocess.run(["runuser", "-u", "postgres", "--", "dropdb", "--if-exists", compare_name],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)


def read_deploy_conf(config: dict, owner_uid: int) -> dict[str, str]:
    """Read D5's authoritative deployment configuration if present."""
    path = Path(config.get("deployment_config", "/etc/nasj/deploy.conf"))
    if not path.exists():
        return {}
    secure_file(path, owner_uid, 0o077)
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise RecoveryError("D5 deployment configuration is malformed")
        key, value = line.split("=", 1)
        if key in values:
            raise RecoveryError(f"duplicate D5 deployment setting: {key}")
        values[key] = value
    return values


def validate_migration_transaction_context(
    config: dict, old_text: str, candidate_text: str, fields: dict[str, str], owner_uid: int
) -> tuple[Path, Path, Path, dict, dict, str, str, str]:
    """Validate release directories, manifests, approvals, and pointers for migration recovery."""
    state = Path(config["d5_state_dir"])
    old, candidate = Path(old_text), Path(candidate_text)
    release_root = Path(config["release_root"]).resolve()
    if old.parent.resolve() != release_root or candidate.parent.resolve() != release_root or old.is_symlink() or candidate.is_symlink():
        raise RecoveryError("migration transaction release paths are unsafe")
    if not old.is_dir() or not candidate.is_dir():
        raise RecoveryError("migration transaction release is missing")
    secure_directory(old, owner_uid)
    secure_directory(candidate, owner_uid)
    secure_file(old / ".release.json", owner_uid, 0o022)
    secure_file(old / ".artifact-sha256", owner_uid, 0o022)
    secure_file(candidate / ".release.json", owner_uid, 0o022)
    secure_file(candidate / ".artifact-sha256", owner_uid, 0o022)
    old_manifest = json.loads((old / ".release.json").read_text())
    candidate_manifest = json.loads((candidate / ".release.json").read_text())
    old_digest = (old / ".artifact-sha256").read_text().strip()
    digest = fields["digest"][7:]
    if candidate_manifest.get("sha") != fields["sha"] or candidate.name != fields["sha"] or \
       (candidate / ".artifact-sha256").read_text().strip() != digest:
        raise RecoveryError("migration candidate identity differs from D5 transaction")
    old_sha = str(old_manifest.get("sha", "bootstrap"))
    expected_approval = f"expand-contract {old_sha} sha256:{digest}"
    if fields.get("migration_approval") != expected_approval:
        raise RecoveryError("migration approval does not bind old and candidate release identities")
    if fields.get("backup_verified") != "true":
        raise RecoveryError("migration transaction has no verified release-bound backup")
    auth_dir = Path(config.get("authorization_dir", "/etc/nasj/releases"))
    claim_dir = Path(config.get("claims_dir", "/var/lib/nasj-deploy/provenance-claims"))
    authorized = False
    auth = auth_dir / fields["sha"]
    if auth.exists():
        secure_file(auth, owner_uid, 0o022)
        authorized = auth.read_text().strip() == f"sha256:{digest}"
    claim = claim_dir / fields["sha"] / "digest"
    if claim.exists():
        secure_file(claim, owner_uid, 0o077)
        authorized = authorized or claim.read_text().strip() == f"sha256:{digest}"
    if not authorized:
        raise RecoveryError("D5 release authorization or provenance claim is missing")
    current_path = state / "current"
    secure_file(current_path, owner_uid, 0o077)
    if current_path.read_text().strip() != f"{old_sha} {old_digest}":
        raise RecoveryError("D5 current pointer is not the pre-migration release")
    current_link = Path(config.get("current_link", "/srv/nasj"))
    if not current_link.is_symlink() or current_link.resolve() != old.resolve():
        raise RecoveryError("D5 canonical release link is not the pre-migration release")
    return state, old, candidate, old_manifest, candidate_manifest, old_sha, old_digest, digest


def release_migration_checksums(release_path: Path) -> dict[str, str]:
    """Return {migration_name: sha256_hex} for all migrations packaged in release_path."""
    migrations_dir = release_path / "apps/api/prisma/migrations"
    if not migrations_dir.is_dir():
        return {}
    checksums: dict[str, str] = {}
    for entry in sorted(migrations_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith(".") or not entry.is_dir():
            continue
        sql_file = entry / "migration.sql"
        if not sql_file.is_file() or sql_file.is_symlink():
            raise RecoveryError(f"candidate migration SQL is missing or unsafe: {entry.name}")
        checksums[entry.name] = hashlib.sha256(sql_file.read_bytes()).hexdigest()
    return checksums


def inspect_prisma_migrations(config: dict, release_path: Path, owner_uid: int) -> dict:
    """Query _prisma_migrations and public table count from the configured migration database."""
    deploy_conf = read_deploy_conf(config, owner_uid)
    env_file = Path(deploy_conf.get("MIGRATION_ENV") or config.get("migration_env", "/etc/nasj/bluegreen/migration.env"))
    values = migration_env(env_file, owner_uid)
    database_url = values.get("MIGRATION_DATABASE_URL") or values.get("DATABASE_URL")
    if not database_url:
        raise RecoveryError("migration database URL is missing from root configuration")
    state = Path(config["d5_state_dir"])
    with tempfile.TemporaryDirectory(prefix="migration-inspect.", dir=state) as directory:
        scratch = Path(directory)
        os.chmod(scratch, 0o700)
        pg_env = pg_environment(database_url, scratch)
        local_socket_postgres = pg_env.get("PGHOST", "").startswith("/") and pg_env.get("PGUSER") == "postgres"
        prefix = ["runuser", "-u", "postgres", "--", "psql"] if local_socket_postgres else ["psql"]
        table_check = subprocess.run(
            [*prefix, "-XAt", "-c",
             "SELECT to_regclass('public._prisma_migrations') IS NOT NULL, "
             "(SELECT count(*) FROM information_schema.tables WHERE table_schema='public')"],
            env=pg_env, text=True, capture_output=True, timeout=30, check=False,
        )
        if table_check.returncode or "|" not in table_check.stdout:
            raise RecoveryError("cannot inspect PostgreSQL migration metadata")
        has_table_raw, count_raw = table_check.stdout.strip().splitlines()[-1].split("|", 1)
        public_tables = int(count_raw)
        unresolved: list[str] = []
        completed: dict[str, str] = {}
        if has_table_raw == "t":
            rows_proc = subprocess.run(
                [*prefix, "-XAt", "-F", "|", "-c",
                 'SELECT migration_name, checksum, finished_at IS NOT NULL, rolled_back_at IS NOT NULL '
                 'FROM public."_prisma_migrations" ORDER BY started_at, migration_name'],
                env=pg_env, text=True, capture_output=True, timeout=30, check=False,
            )
            if rows_proc.returncode:
                raise RecoveryError("cannot query _prisma_migrations metadata")
            for line in rows_proc.stdout.splitlines():
                if not line.strip():
                    continue
                name, checksum, finished, rolled_back = line.split("|", 3)
                if finished != "t" and rolled_back != "t":
                    unresolved.append(name)
                elif finished == "t" and rolled_back != "t":
                    completed[name] = checksum
        return {
            "expected": release_migration_checksums(release_path),
            "unresolved": unresolved,
            "completed": completed,
            "public_tables": public_tables,
        }


def run_schema_check(config: dict, release_path: Path, owner_uid: int, cmd, *, use_migration_env: bool = False) -> str:
    """Execute release_path's deploy-check-schema.mjs and require exit 0."""
    script = release_path / "apps/api/scripts/deploy-check-schema.mjs"
    if not script.is_file() or script.is_symlink():
        raise RecoveryError(f"schema verification script is missing in {release_path}")
    if script.stat().st_size == 0:
        return "SCHEMA_READY"
    deploy_conf = read_deploy_conf(config, owner_uid)
    node_bin = deploy_conf.get("NODE_BIN") or config.get("node_bin") or "/usr/local/bin/node"
    env_key = "migration_env" if use_migration_env else "runtime_env"
    conf_key = "MIGRATION_ENV" if use_migration_env else "RUNTIME_ENV"
    user_key = "migration_user" if use_migration_env else "runtime_user"
    user_conf_key = "MIGRATION_USER" if use_migration_env else "RUNTIME_USER"
    env_path = deploy_conf.get(conf_key) or config.get(env_key) or (
        "/etc/nasj/blue-green/migration.env" if use_migration_env else "/etc/nasj/runtime.env"
    )
    user = deploy_conf.get(user_conf_key) or config.get(user_key)
    argv = [node_bin, f"--env-file={env_path}", str(script)]
    if os.geteuid() == 0 and user:
        argv = ["runuser", "-u", user, "--", *argv]
    result = cmd(argv, check=False)
    if result.returncode != 0:
        raise RecoveryError(
            f"schema compatibility check failed (exit={result.returncode}) for {release_path.name}"
        )
    return (result.stdout or "").strip()


def record_migration_history(state: Path, pending: Path, prefix: str, record: dict, owner_uid: int) -> Path:
    history = state / "recovery-history"
    history.mkdir(mode=0o700, exist_ok=True)
    secure_directory(history, owner_uid)
    payload = dict(record)
    payload.setdefault("pending_sha256", hashlib.sha256(pending.read_bytes()).hexdigest())
    payload.setdefault("reconciled_at_epoch", int(time.time()))
    record_path = history / f"{prefix}-{int(time.time())}.json"
    atomic_write(record_path, (json.dumps(payload, sort_keys=True) + "\n").encode())
    return record_path


def unlink_pending_fsync(pending: Path, state: Path) -> None:
    pending.unlink()
    dfd = os.open(state, os.O_DIRECTORY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def _complete_native_activation(config: dict, pending: Path, old_text: str, candidate: Path,
                                fields: dict[str, str], owner_uid: int, cmd) -> None:
    deploy_conf = read_deploy_conf(config, owner_uid)
    node_bin = deploy_conf.get("NODE_BIN") or config.get("node_bin") or "/usr/local/bin/node"
    runtime_env = config.get("runtime_env") or deploy_conf.get("RUNTIME_ENV") or "/etc/nasj/runtime.env"
    runtime_user = config.get("runtime_user") or deploy_conf.get("RUNTIME_USER") or "nasj"
    public_url = config.get("public_health_url") or deploy_conf.get("PUBLIC_HEALTH_URL") or "https://localhost/api/health/ready"
    current_link = Path(config.get("current_link", "/srv/nasj"))
    state = Path(config["d5_state_dir"])
    digest = fields["digest"][7:]
    cmd(["systemctl", "stop", config.get("legacy_worker_unit", "nasj-worker.service")])
    stage = Path(tempfile.mkdtemp(prefix=".nasj-recovery-switch.", dir=current_link.parent))
    try:
        link = stage / "current"
        link.symlink_to(candidate)
        os.replace(link, current_link)
        dfd = os.open(current_link.parent, os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        stage.rmdir()
    cmd(["systemctl", "restart", "nasj-api.service", "nasj-web.service"])
    deadline = time.monotonic() + int(config.get("ready_timeout", 60))
    while time.monotonic() < deadline:
        api_ok = cmd(["curl", "-fsS", "--max-time", "5", "http://127.0.0.1:3001/api/health/ready"], False).returncode == 0
        web_ok = cmd(["curl", "-fsS", "--max-time", "5", "-o", "/dev/null", "http://127.0.0.1:3000/"], False).returncode == 0
        pub_ok = cmd(["curl", "-fsS", "--max-time", "5", public_url], False).returncode == 0
        if api_ok and web_ok and pub_ok:
            break
        time.sleep(1)
    else:
        raise RecoveryError("completed migration candidate failed readiness; transaction retained at migration_complete")
    worker_unit = config.get("legacy_worker_unit", "nasj-worker.service")
    cmd(["systemctl", "start", worker_unit])
    if cmd(["systemctl", "is-active", "--quiet", worker_unit], False).returncode != 0:
        raise RecoveryError("completed migration candidate worker failed to start")
    worker_argv = [node_bin, f"--env-file={runtime_env}", str(current_link / "apps/api/dist/jobs/main.js"), "--status"]
    if os.geteuid() == 0:
        worker_argv = ["runuser", "-u", runtime_user, "--", *worker_argv]
    cmd(worker_argv)
    atomic_write(state / "previous", (old_text + "\n").encode())
    atomic_write(state / "current", f"{fields['sha']} {digest}\n".encode())
    unlink_pending_fsync(pending, state)


def resolve_migration_phase(config: dict, pending: Path, old_text: str, candidate_text: str,
                            fields: dict[str, str], owner_uid: int, observation: str | None,
                            cmd, lock_fd: int) -> str:
    """Reconcile an interrupted D5 migration phase under explicit operator classification."""
    phase = fields.get("phase")
    if phase == "migration_reconciled_no_effect":
        return finish_no_effect_migration_reconciliation(config, pending, old_text, candidate_text,
                                                         fields, owner_uid)
    if phase == "migration_reconciled_partial":
        return finish_partial_migration_reconciliation(config, pending, old_text, fields, owner_uid)
    if phase == "migration_complete" and observation != "completed_unrecorded":
        raise RecoveryError("D5 migration is complete but activation was not recorded; authorized activation resume is required; transaction retained")
    if observation not in MIGRATION_OBSERVATIONS:
        raise RecoveryError(
            "migration observation must be explicitly classified as never_started, "
            "transaction_rolled_back, post_backup_app_writes, partial_applied, or completed_unrecorded"
        )
    if phase not in MIGRATION_PHASES:
        raise RecoveryError("no interrupted migration phase is present")

    state, old, candidate, old_manifest, candidate_manifest, old_sha, old_digest, digest = \
        validate_migration_transaction_context(config, old_text, candidate_text, fields, owner_uid)

    if observation in {"never_started", "transaction_rolled_back"}:
        result = compare_database_with_backup(config, fields, owner_uid)
        if result["database_state"] != "identical_to_verified_backup":
            raise RecoveryError("database differs from its release-bound backup; migration may be partial or completed; operator recovery authorization required")
        # Preserve a durable D5 reconciliation record before removing the pending
        # transaction. The database and application release are not rewritten.
        record_path = record_migration_history(
            state, pending, f"migration-{fields['sha']}",
            {"kind": "migration_no_effect_reconciled", "observation": observation,
             "candidate_sha": fields["sha"], "candidate_digest": fields["digest"],
             "old_release": old_text, "old_sha": old_sha, "old_digest": old_digest, **result},
            owner_uid,
        )
        merged = dict(fields)
        merged.update({"phase": "migration_reconciled_no_effect", "reconciliation": observation,
                       "recovery_record": str(record_path)})
        lines = [old_text, candidate_text] + [f"{key}={value}" for key, value in merged.items()]
        atomic_write(pending, ("\n".join(lines) + "\n").encode())
        unlink_pending_fsync(pending, state)
        return f"D5_MIGRATION_RECOVERED_NO_EFFECT classification={observation} backup_id={result['backup_id']}"

    if observation == "post_backup_app_writes":
        result = compare_database_with_backup(config, fields, owner_uid)
        if result.get("schema_live") != result.get("schema_backup"):
            raise RecoveryError("database schema differs from release-bound backup; cannot classify as post_backup_app_writes")
        db_meta = inspect_prisma_migrations(config, old, owner_uid)
        if db_meta["unresolved"]:
            raise RecoveryError("unresolved failed migration exists in _prisma_migrations; cannot classify as post_backup_app_writes")
        cand_expected = release_migration_checksums(candidate)
        old_expected = db_meta["expected"]
        if any(name in db_meta["completed"] for name in cand_expected if name not in old_expected):
            raise RecoveryError("candidate migration appears applied in _prisma_migrations; cannot classify as post_backup_app_writes")
        run_schema_check(config, old, owner_uid, cmd, use_migration_env=False)
        record_path = record_migration_history(
            state, pending, f"migration-{fields['sha']}",
            {"kind": "migration_post_backup_writes_reconciled", "observation": observation,
             "candidate_sha": fields["sha"], "candidate_digest": fields["digest"],
             "old_release": old_text, "old_sha": old_sha, "old_digest": old_digest,
             "applied_migration_count": len(db_meta["completed"]), **result},
            owner_uid,
        )
        merged = dict(fields)
        merged.update({"phase": "migration_reconciled_no_effect", "reconciliation": observation,
                       "recovery_record": str(record_path)})
        lines = [old_text, candidate_text] + [f"{key}={value}" for key, value in merged.items()]
        atomic_write(pending, ("\n".join(lines) + "\n").encode())
        unlink_pending_fsync(pending, state)
        return f"D5_MIGRATION_RECOVERED_NO_EFFECT classification=post_backup_app_writes backup_id={result['backup_id']}"

    if observation == "partial_applied":
        approvals_dir = Path(config.get("approvals_dir", "/etc/nasj/approvals"))
        reconcile_file = approvals_dir / f"{fields['sha']}.reconcile"
        if not reconcile_file.exists():
            raise RecoveryError("operator reconciliation approval is missing for partial_applied; retaining pending transaction")
        secure_file(reconcile_file, owner_uid, 0o077)
        expected_reconcile = f"reconcile partial_applied {old_sha} sha256:{digest}"
        if reconcile_file.read_text().strip() != expected_reconcile:
            raise RecoveryError("operator reconciliation approval is invalid for partial_applied; retaining pending transaction")
        db_meta = inspect_prisma_migrations(config, old, owner_uid)
        if db_meta["unresolved"]:
            raise RecoveryError("unresolved failed migration row remains in _prisma_migrations; resolve database state before D5 reconciliation")
        run_schema_check(config, old, owner_uid, cmd, use_migration_env=False)
        result = compare_database_with_backup(config, fields, owner_uid)
        record_path = record_migration_history(
            state, pending, f"migration-partial-{fields['sha']}",
            {"kind": "migration_partial_reconciled", "observation": observation,
             "candidate_sha": fields["sha"], "candidate_digest": fields["digest"],
             "old_release": old_text, "old_sha": old_sha, "old_digest": old_digest,
             "reconcile_approval": expected_reconcile,
             "public_tables": db_meta["public_tables"],
             "applied_migration_count": len(db_meta["completed"]), **result},
            owner_uid,
        )
        merged = dict(fields)
        merged.update({"phase": "migration_reconciled_partial", "reconciliation": observation,
                       "recovery_record": str(record_path)})
        lines = [old_text, candidate_text] + [f"{key}={value}" for key, value in merged.items()]
        atomic_write(pending, ("\n".join(lines) + "\n").encode())
        unlink_pending_fsync(pending, state)
        return f"D5_MIGRATION_RECOVERED_PARTIAL classification=partial_applied backup_id={result['backup_id']}"

    # observation == "completed_unrecorded"
    deploy_conf = read_deploy_conf(config, owner_uid)
    node_bin = config.get("node_bin") or deploy_conf.get("NODE_BIN")
    if node_bin and candidate_manifest.get("node"):
        node_ver = cmd([node_bin, "--version"]).stdout.strip()
        if node_ver != candidate_manifest.get("node"):
            raise RecoveryError("candidate runtime node version mismatches host NODE_BIN")
    if fields.get("strategy") == "blue-green":
        if not old_manifest.get("worker_protocol") or old_manifest.get("worker_protocol") != candidate_manifest.get("worker_protocol"):
            raise RecoveryError("worker protocol compatibility is unproven for completed migration activation")
    db_meta = inspect_prisma_migrations(config, candidate, owner_uid)
    expected = db_meta["expected"]
    if not expected:
        raise RecoveryError("candidate release contains no migration definitions to verify completed_unrecorded")
    if db_meta["unresolved"]:
        raise RecoveryError("unresolved failed migration row exists in _prisma_migrations; cannot classify as completed_unrecorded")
    for name, expected_sum in expected.items():
        if name not in db_meta["completed"]:
            raise RecoveryError(f"candidate migration {name} is not recorded as finished in _prisma_migrations")
        if db_meta["completed"][name] != expected_sum:
            raise RecoveryError(f"candidate migration {name} checksum mismatch in _prisma_migrations")
    schema_out = run_schema_check(config, candidate, owner_uid, cmd, use_migration_env=True)
    if (candidate / "apps/api/scripts/deploy-check-schema.mjs").stat().st_size > 0 and "SCHEMA_READY" not in schema_out:
        raise RecoveryError("candidate deploy-check-schema.mjs did not report SCHEMA_READY")
    manifest, _ = release_bound_backup(config, fields, owner_uid)
    record_path = record_migration_history(
        state, pending, f"migration-completed-{fields['sha']}",
        {"kind": "migration_completed_reconciled", "observation": observation,
         "candidate_sha": fields["sha"], "candidate_digest": fields["digest"],
         "old_release": old_text, "old_sha": old_sha, "old_digest": old_digest,
         "verified_migrations": sorted(expected.keys()),
         "public_tables": db_meta["public_tables"],
         "backup_id": str(manifest["id"]), "backup_digest": str(manifest["sha256"])},
        owner_uid,
    )
    merged = dict(fields)
    merged.update({"phase": "migration_complete", "reconciliation": observation,
                   "recovery_record": str(record_path)})
    lines = [old_text, candidate_text] + [f"{key}={value}" for key, value in merged.items()]
    atomic_write(pending, ("\n".join(lines) + "\n").encode())
    if fields.get("strategy") == "native":
        _complete_native_activation(config, pending, old_text, candidate, fields, owner_uid, cmd)
        return f"D5_MIGRATION_COMPLETED_AND_ACTIVATED sha={fields['sha']} migrations={len(expected)} backup_id={manifest['id']}"
    if config.get("p4_complete") is not True:
        raise RecoveryError("D5 migration verified and recorded as migration_complete; blue-green p4_complete disabled; transaction retained")
    merged["phase"] = "activating"
    atomic_write(pending, ("\n".join([old_text, candidate_text] + [f"{k}={v}" for k, v in merged.items()]) + "\n").encode())
    adapter = config.get("bluegreen_adapter", "/usr/local/libexec/nasj-bluegreen-activate")
    cmd([adapter, "activate", old_text, candidate_text, fields["sha"], digest, str(lock_fd)])
    current_link = Path(config.get("current_link", "/srv/nasj"))
    stage = Path(tempfile.mkdtemp(prefix=".nasj-recovery-switch.", dir=current_link.parent))
    try:
        link = stage / "current"
        link.symlink_to(candidate)
        os.replace(link, current_link)
    finally:
        stage.rmdir()
    atomic_write(state / "previous", (old_text + "\n").encode())
    atomic_write(state / "current", f"{fields['sha']} {digest}\n".encode())
    unlink_pending_fsync(pending, state)
    return f"D5_MIGRATION_COMPLETED_AND_ACTIVATED sha={fields['sha']} migrations={len(expected)} backup_id={manifest['id']}"


def finish_partial_migration_reconciliation(config: dict, pending: Path, old_text: str,
                                            fields: dict[str, str], owner_uid: int) -> str:
    """Finish unlinking pending if partial migration recovery crashed after journaling."""
    state = Path(config["d5_state_dir"])
    record_path = Path(fields.get("recovery_record", ""))
    history = state / "recovery-history"
    if record_path.parent != history:
        raise RecoveryError("persisted partial migration recovery record is outside D5 history")
    secure_file(record_path, owner_uid, 0o077)
    record = json.loads(record_path.read_text())
    if record.get("kind") != "migration_partial_reconciled" or \
       record.get("candidate_sha") != fields.get("sha") or \
       record.get("candidate_digest") != fields.get("digest") or \
       record.get("old_release") != old_text:
        raise RecoveryError("persisted partial migration recovery record does not bind the pending transaction")
    db_meta = inspect_prisma_migrations(config, Path(old_text), owner_uid)
    if db_meta["unresolved"]:
        raise RecoveryError("unresolved failed migration row appeared during partial recovery; pending state retained")
    unlink_pending_fsync(pending, state)
    return f"D5_MIGRATION_RECOVERED_PARTIAL classification=partial_applied backup_id={record['backup_id']}"


def finish_no_effect_migration_reconciliation(config: dict, pending: Path, old_text: str,
                                              candidate_text: str, fields: dict[str, str],
                                              owner_uid: int) -> str:
    """Finish the unlink step if recovery itself was interrupted after journaling."""
    observation = fields.get("reconciliation")
    if observation not in {"never_started", "transaction_rolled_back", "post_backup_app_writes"}:
        raise RecoveryError("persisted no-effect reconciliation classification is invalid")
    state = Path(config["d5_state_dir"])
    record_path = Path(fields.get("recovery_record", ""))
    history = state / "recovery-history"
    if record_path.parent != history:
        raise RecoveryError("persisted migration recovery record is outside D5 history")
    secure_file(record_path, owner_uid, 0o077)
    try:
        record = json.loads(record_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise RecoveryError("persisted migration recovery record is invalid") from exc
    expected_kind = "migration_post_backup_writes_reconciled" if observation == "post_backup_app_writes" else "migration_no_effect_reconciled"
    if record.get("kind") != expected_kind or \
       record.get("candidate_sha") != fields.get("sha") or \
       record.get("candidate_digest") != fields.get("digest") or \
       record.get("old_release") != old_text or \
       record.get("observation") != observation:
        raise RecoveryError("persisted migration recovery record does not bind the pending transaction")
    current = state / "current"
    secure_file(current, owner_uid, 0o077)
    if current.read_text().strip() != f"{record['old_sha']} {record['old_digest']}":
        raise RecoveryError("D5 current release changed during migration recovery; pending state retained")
    link = Path(config.get("current_link", "/srv/nasj"))
    old = Path(old_text)
    if not link.is_symlink() or link.resolve() != old.resolve():
        raise RecoveryError("D5 canonical release link changed during migration recovery")
    # Recompare before clearing the transaction: the app may have written data
    # after the first recovery process persisted its reconciliation record.
    verified = compare_database_with_backup(config, fields, owner_uid)
    if verified.get("backup_id") != record.get("backup_id") or \
       verified.get("backup_digest") != record.get("backup_digest"):
        raise RecoveryError("release-bound backup changed during recovery; pending state retained")
    if observation == "post_backup_app_writes":
        if verified.get("schema_live") != record.get("schema_backup"):
            raise RecoveryError("database schema changed during post_backup_app_writes recovery; pending state retained")
    elif verified.get("database_state") != "identical_to_verified_backup":
        raise RecoveryError("database or release-bound backup changed during recovery; pending state retained")
    unlink_pending_fsync(pending, state)
    return f"D5_MIGRATION_RECOVERED_NO_EFFECT classification={observation} backup_id={record['backup_id']}"


def held_lock(fd: int) -> None:
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        raise RecoveryError("D5 deployment lock is occupied") from exc


def recover_installation(config: dict, cmd) -> str:
    journal = Path(config.get("install_journal", "/var/lib/nasj-deploy/bluegreen-install/install-transaction.json"))
    state = Path(config["d5_state_dir"])
    secure_directory(state, int(config.get("owner_uid", 0)))
    if journal.parent.parent.resolve() != state.resolve():
        raise RecoveryError("package journal is outside the D5 state directory")
    if journal.parent.exists():
        secure_directory(journal.parent, int(config.get("owner_uid", 0)))
    if not journal.exists():
        return "clean"
    secure_file(journal, int(config.get("owner_uid", 0)), 0o077)
    try:
        transaction = json.loads(journal.read_text())
        entries = transaction["entries"]
        if transaction.get("phase") not in {"snapshotted", "replacing", "applied_unvalidated", "committed", "rolled_back"}:
            raise ValueError("unknown installation journal phase")
        allowed = {
            "usr/local/libexec/nasj-bluegreen-activate",
            "usr/local/libexec/nasj-bluegreen-api",
            "usr/local/libexec/nasj-bluegreen-recovery-guard",
            "usr/local/libexec/nasj-bluegreen-recover.py",
            "usr/local/libexec/nasj-bluegreen-web",
            "usr/local/libexec/nasj-bluegreen-worker",
            "usr/local/libexec/nasj-package-transaction.py",
            "usr/local/sbin/nasj-deploy",
            "etc/nasj/bluegreen/adapter.json",
            "etc/nasj/bluegreen/nginx-blue-green.conf.example",
            "etc/nasj/activation-strategy",
            "etc/systemd/system/nasj-api@.service",
            "etc/systemd/system/nasj-web@.service",
            "etc/systemd/system/nasj-worker@.service",
            "etc/systemd/system/nasj-bluegreen-recover.service",
        }
        for entry in entries:
            rel = entry["path"]
            if not isinstance(rel, str) or rel not in allowed:
                raise ValueError("installation journal contains an out-of-package path")
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise RecoveryError("installation journal is invalid; refusing package rollback") from exc
    if transaction["phase"] in {"committed", "rolled_back"}:
        return "clean"
    utility = config.get("package_transaction", "/usr/local/libexec/nasj-package-transaction.py")
    utility_path = Path(utility)
    if not utility_path.is_file() or utility_path.is_symlink():
        raise RecoveryError("installation journal exists but trusted package transaction utility is unavailable")
    utility_stat = utility_path.stat()
    if utility_stat.st_uid != int(config.get("owner_uid", 0)) or stat.S_IMODE(utility_stat.st_mode) != 0o755:
        raise RecoveryError("package transaction utility ownership or mode is unsafe")
    result = cmd(["/usr/bin/python3", utility, "recover", "--root", config.get("install_root", "/")])
    if result.returncode:
        raise RecoveryError("interrupted package installation could not be restored")
    return "recovered"


def configured_activation_strategy(config: dict, owner_uid: int) -> str:
    """Read D5's existing deployment setting; absence keeps native activation."""
    path = Path(config.get("deployment_config", "/etc/nasj/deploy.conf"))
    if not path.exists():
        return "native"
    secure_file(path, owner_uid, 0o077)
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise RecoveryError("D5 deployment configuration is malformed")
        key, value = line.split("=", 1)
        if key in values:
            raise RecoveryError(f"duplicate D5 deployment setting: {key}")
        values[key] = value
    strategy = values.get("ACTIVATION_STRATEGY", "native")
    if strategy not in {"native", "blue-green"}:
        raise RecoveryError("D5 activation strategy is invalid; refusing startup recovery")
    return strategy


def recover_active_slot(config: dict, cmd, owner_uid: int) -> str:
    """Rebuild volatile blue-green runtime state from D5's committed state.

    systemd runs this before Nginx. The D5 current record, canonical release
    link, and actual active-route symlink must agree before services start.
    """
    if configured_activation_strategy(config, owner_uid) != "blue-green":
        return "NO_PENDING_D5_TRANSACTION"
    migration_pending = Path(config.get("migration_pending", "/var/lib/nasj-deploy/migration.pending"))
    if migration_pending.exists():
        raise RecoveryError("D5 migration remains pending; refusing active-slot startup")

    state = Path(config["d5_state_dir"])
    current_path = state / "current"
    secure_file(current_path, owner_uid, 0o077)
    current = current_path.read_text().strip()
    match = re.fullmatch(r"([0-9a-f]{40}) ([0-9a-f]{64})", current)
    if not match:
        raise RecoveryError("D5 current release identity is malformed; refusing active-slot startup")
    sha, digest = match.groups()

    release_root = Path(config["release_root"])
    secure_directory(release_root, owner_uid)
    release = release_root / sha
    if release.is_symlink() or not release.is_dir():
        raise RecoveryError("D5 current release directory is missing or unsafe")
    secure_directory(release, owner_uid)
    secure_file(release / ".release.json", owner_uid, 0o022)
    secure_file(release / ".artifact-sha256", owner_uid, 0o022)
    manifest = json.loads((release / ".release.json").read_text())
    if manifest.get("sha") != sha or (release / ".artifact-sha256").read_text().strip() != digest:
        raise RecoveryError("D5 current release manifest or digest disagrees with its committed identity")
    if not isinstance(manifest.get("worker_protocol"), str) or not manifest["worker_protocol"]:
        raise RecoveryError("current release has no worker protocol contract; refusing worker startup")

    claims = Path(config.get("claims_dir", "/var/lib/nasj-deploy/provenance-claims"))
    auth_dir = Path(config.get("authorization_dir", "/etc/nasj/releases"))
    authorized = False
    claim = claims / sha / "digest"
    auth = auth_dir / sha
    if claims.exists():
        secure_directory(claims, owner_uid)
    if auth_dir.exists():
        secure_directory(auth_dir, owner_uid)
    for receipt in (claim, auth):
        if receipt.exists():
            secure_file(receipt, owner_uid, 0o022 if receipt == auth else 0o077)
            authorized = authorized or receipt.read_text().strip() == f"sha256:{digest}"
    if not authorized:
        raise RecoveryError("D5 current release authorization is missing or mismatched")

    current_link = Path(config.get("current_link", "/srv/nasj"))
    if not current_link.is_symlink() or current_link.resolve() != release.resolve():
        raise RecoveryError("D5 current pointer and canonical release link disagree")
    routes = Path(config["routes_dir"])
    active_route = Path(config["active_route"])
    secure_directory(routes, owner_uid)
    expected_routes = {slot: routes / f"routes.{slot}.conf" for slot in ("blue", "green")}
    if not active_route.is_symlink():
        raise RecoveryError("active D5 route is not a slot symlink")
    observed_route = active_route.resolve()
    slot = next((name for name, route in expected_routes.items() if observed_route == route.resolve()), None)
    if slot is None:
        raise RecoveryError("active D5 route does not select a known slot")

    ports = config["ports"][slot]
    route_file = expected_routes[slot]
    secure_file(route_file, owner_uid, 0o022)
    expected_config = (
        f"upstream nasj_api {{ server 127.0.0.1:{ports['api']}; }}\n"
        f"upstream nasj_web {{ server 127.0.0.1:{ports['web']}; }}\n"
    )
    if route_file.read_text() != expected_config:
        raise RecoveryError("active route content does not match the selected slot's private ports")
    cmd([config["nginx_bin"], "-t", "-c", config["nginx_config"]])

    env_dir = Path(config.get("slot_env_dir", "/run/nasj-bluegreen"))
    env_dir.mkdir(parents=True, exist_ok=True)
    env_dir_stat = env_dir.stat()
    if env_dir_stat.st_uid != owner_uid or stat.S_IMODE(env_dir_stat.st_mode) & 0o077:
        raise RecoveryError("blue-green runtime environment directory permissions are unsafe")
    runtime_env = config.get("runtime_env", "/etc/nasj/runtime.env")
    for kind in ("api", "web", "worker"):
        fields = [f"RUNTIME_ENV={runtime_env}", f"RELEASE_PATH={release}"]
        if kind != "worker":
            fields.append(f"{kind.upper()}_PORT={ports[kind]}")
        if kind == "web":
            fields.append(f"API_INTERNAL_URL=http://127.0.0.1:{ports['api']}")
        atomic_write(env_dir / f"{kind}-{slot}.env", ("\n".join(fields) + "\n").encode())

    def active(unit: str) -> bool:
        return cmd(["systemctl", "is-active", "--quiet", unit], False).returncode == 0

    other = "green" if slot == "blue" else "blue"
    for unit in (f"nasj-api@{slot}.service", f"nasj-web@{slot}.service"):
        if not active(unit):
            cmd(["systemctl", "start", unit])

    deadline = time.monotonic() + int(config.get("ready_timeout", 45))
    while time.monotonic() < deadline:
        api_ok = cmd(["curl", "-fsS", "--max-time", "2", f"http://127.0.0.1:{ports['api']}/api/health/ready"], False).returncode == 0
        web_ok = cmd(["curl", "-fsS", "--max-time", "2", "-o", "/dev/null", f"http://127.0.0.1:{ports['web']}/"], False).returncode == 0
        if active(f"nasj-api@{slot}.service") and active(f"nasj-web@{slot}.service") and api_ok and web_ok:
            break
        time.sleep(.25)
    else:
        raise RecoveryError(f"committed {slot} API/web services failed private readiness")

    # The committed route has no pending drain. Retire any stale non-routed
    # slot services only after the selected slot is proven ready.
    for unit in (f"nasj-api@{other}.service", f"nasj-web@{other}.service"):
        if active(unit):
            cmd(["systemctl", "stop", unit])
            if active(unit):
                raise RecoveryError(f"stale {other} service did not stop")

    worker_units = [f"nasj-worker@{name}.service" for name in ("blue", "green") if active(f"nasj-worker@{name}.service")]
    legacy = config.get("legacy_worker_unit", "nasj-worker.service")
    legacy_active = active(legacy)
    if len(worker_units) > 1 or (worker_units and legacy_active):
        raise RecoveryError("singleton worker ownership is ambiguous during active-slot startup")
    wanted = f"nasj-worker@{slot}.service"
    current_worker = worker_units[0] if worker_units else None
    if current_worker and current_worker != wanted:
        raise RecoveryError("singleton worker release does not match the committed active slot")
    if legacy_active:
        # D5's already-committed blue-green selection supersedes the native
        # worker. Stop it before acquiring the slot's persistent flock.
        cmd(["systemctl", "stop", legacy])
        if active(legacy):
            raise RecoveryError("legacy D5 worker did not stop before slot ownership handover")
    if not current_worker:
        cmd(["systemctl", "start", wanted])
    if not active(wanted):
        raise RecoveryError("committed active-slot worker failed to acquire singleton ownership")
    if active(legacy) or active(f"nasj-worker@{other}.service"):
        raise RecoveryError("more than one D5 singleton worker is active after startup recovery")
    return f"ACTIVE_BLUE_GREEN_SLOT_RECOVERED slot={slot} sha={sha}"


LIFECYCLE_PHASES = {"lifecycle_preparing", "lifecycle_starting", "lifecycle_routing",
                    "lifecycle_worker", "lifecycle_retiring", "lifecycle_committing"}


def lifecycle_release(config, owner_uid):
    state = Path(config["d5_state_dir"])
    root = Path(config["release_root"])
    secure_directory(root, owner_uid)
    for name in ("current", "previous"):
        secure_file(state / name, owner_uid)
    sha, digest = (state / "current").read_text().split()
    if not SHA.fullmatch(sha) or not DIGEST.fullmatch(digest):
        raise RecoveryError("invalid current lifecycle release identity")
    release = root / sha
    previous = Path((state / "previous").read_text().strip())
    for candidate in (release, previous):
        if candidate.parent != root or not SHA.fullmatch(candidate.name):
            raise RecoveryError("invalid lifecycle release path")
        secure_directory(candidate, owner_uid)
        secure_file(candidate / ".release.json", owner_uid, 0o022)
        secure_file(candidate / ".artifact-sha256", owner_uid, 0o022)
        manifest = json.loads((candidate / ".release.json").read_text())
        recorded = (candidate / ".artifact-sha256").read_text().strip()
        if (manifest.get("sha") != candidate.name or not DIGEST.fullmatch(recorded) or
                (candidate == release and not manifest.get("worker_protocol"))):
            raise RecoveryError("lifecycle release manifest or digest is invalid")
        if candidate == release and recorded != digest:
            raise RecoveryError("installed release digest disagrees with D5 current")
    link = Path(config.get("current_link", "/srv/nasj"))
    if not link.is_symlink() or link.resolve() != release:
        raise RecoveryError("current release pointers disagree")
    receipts = (Path(config["claims_dir"]) / sha / "digest",
                Path(config["authorization_dir"]) / sha)
    for receipt in receipts:
        if receipt.exists():
            secure_directory(receipt.parent, owner_uid)
            secure_file(receipt, owner_uid, 0o022)
            if receipt.read_text().strip() == f"sha256:{digest}":
                return release, digest
    raise RecoveryError("current release has no matching D5 authorization")


def lifecycle_units(slot):
    suffix = "" if slot == "native" else f"@{slot}"
    return tuple(f"nasj-{kind}{suffix}.service" for kind in ("api", "web", "worker"))


def lifecycle_route(config, slot):
    return Path(config["routes_dir"]) / f"routes.{slot}.conf"


def lifecycle_ports(config, slot):
    return {"api": 3001, "web": 3000} if slot == "native" else config["ports"][slot]


def lifecycle_probe(config, slot, cmd):
    ports = lifecycle_ports(config, slot)
    api = cmd(["curl", "-fsS", "--max-time", "2",
               f"http://127.0.0.1:{ports['api']}/api/health/ready"], False)
    web = cmd(["curl", "-fsS", "--max-time", "2", "-o", "/dev/null",
               f"http://127.0.0.1:{ports['web']}/"], False)
    return api.returncode == web.returncode == 0 and bool(
        re.search(r'"status"\s*:\s*"ready"', api.stdout)
    )


def lifecycle_start(config, release, slot, owner_uid, cmd):
    if slot != "native":
        env_dir = Path(config["slot_env_dir"])
        env_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        secure_directory(env_dir, owner_uid, 0o077)
        runtime = read_deploy_conf(config, owner_uid)["RUNTIME_ENV"]
        ports = lifecycle_ports(config, slot)
        for kind in ("api", "web", "worker"):
            fields = f"RUNTIME_ENV={runtime}\nRELEASE_PATH={release}\n"
            if kind in ports:
                fields += f"{kind.upper()}_PORT={ports[kind]}\n"
            if kind == "web":
                fields += f"API_INTERNAL_URL=http://127.0.0.1:{ports['api']}\n"
            atomic_write(env_dir / f"{kind}-{slot}.env", fields.encode())
    cmd(["systemctl", "start", *lifecycle_units(slot)[:2]])
    deadline = time.monotonic() + int(config["ready_timeout"])
    while time.monotonic() < deadline:
        if lifecycle_probe(config, slot, cmd):
            return
        time.sleep(0.25)
    raise RecoveryError(f"{slot} lifecycle private readiness failed")


def lifecycle_switch(config, slot, owner_uid, cmd, nginx_running):
    route = lifecycle_route(config, slot)
    secure_directory(route.parent, owner_uid)
    ports = lifecycle_ports(config, slot)
    atomic_write(route, (f"upstream nasj_api {{ server 127.0.0.1:{ports['api']}; }}\n"
                         f"upstream nasj_web {{ server 127.0.0.1:{ports['web']}; }}\n").encode(), 0o644)
    active = Path(config["active_route"])
    secure_directory(active.parent, owner_uid)
    with tempfile.TemporaryDirectory(dir=active.parent) as work:
        link = Path(work) / "active"
        link.symlink_to(route)
        os.replace(link, active)
        fd = os.open(active.parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    cmd([config["nginx_bin"], "-t", "-c", config["nginx_config"]])
    if nginx_running:
        unit = config["nginx_unit"]
        if cmd(["systemctl", "start", unit], False).returncode:
            result = cmd(["systemctl", "show", "--value", "--property=Result", unit])
            if result.stdout.strip() != "start-limit-hit":
                raise RecoveryError("Nginx failed to start with the validated lifecycle route")
            # Consecutive cutover and recovery can exhaust the systemd burst.
            # Retry once after a successful configuration validation.
            cmd(["systemctl", "reset-failed", unit])
            cmd(["systemctl", "start", unit])


def lifecycle_strategy(config, slot, owner_uid):
    path = Path(config.get("deployment_config", "/etc/nasj/deploy.conf"))
    secure_file(path, owner_uid)
    strategy = "native" if slot == "native" else "blue-green"
    text = re.sub(r"(?m)^ACTIVATION_STRATEGY=.*\n?", "", path.read_text())
    atomic_write(path, (text.rstrip("\n") + f"\nACTIVATION_STRATEGY={strategy}\n").encode())
    adapter = Path(config.get("lifecycle_adapter_path", "/etc/nasj/bluegreen/adapter.json"))
    secure_file(adapter, owner_uid)
    settings = json.loads(adapter.read_text())
    settings["p4_complete"] = slot != "native"
    atomic_write(adapter, (json.dumps(settings, indent=2) + "\n").encode())


def lifecycle_transition(config, release, digest, source, target, owner_uid, cmd, *, recover=False,
                         nginx_running=True):
    pending = Path(config["pending"])
    state = pending.parent

    def phase(name):
        record = (f"{release}\n{release}\nstrategy=native\nphase=lifecycle_{name}\n"
                  f"sha={release.name}\ndigest=sha256:{digest}\nmigration=unchanged\n"
                  f"source_slot={source}\ntarget_slot={target}\n")
        atomic_write(pending, record.encode())

    def active(unit):
        return cmd(["systemctl", "is-active", "--quiet", unit], False).returncode == 0

    chosen = source if recover else target
    units = lifecycle_units(chosen)
    other_units = [lifecycle_units(slot) for slot in ("native", "blue", "green") if slot != chosen]
    phase("starting")
    lifecycle_start(config, release, chosen, owner_uid, cmd)
    phase("routing")
    if nginx_running:
        # This is a bounded maintenance cutover. Stopping Nginx waits for the
        # unit's configured graceful shutdown before the old service retires.
        cmd(["systemctl", "stop", config["nginx_unit"]])
    lifecycle_switch(config, chosen, owner_uid, cmd, nginx_running)
    phase("worker")
    cmd(["systemctl", "stop", *(group[2] for group in other_units)])
    if any(active(group[2]) for group in other_units):
        raise RecoveryError("previous worker is still active")
    cmd(["systemctl", "start", units[2]])
    phase("retiring")
    cmd(["systemctl", "stop", *(unit for group in other_units for unit in group[:2])])
    native = lifecycle_units("native")
    cmd(["systemctl", "enable" if chosen == "native" else "disable", *native])
    if not all(active(unit) for unit in units) or any(
        active(unit) for group in other_units for unit in group
    ):
        raise RecoveryError("lifecycle service ownership is inconsistent")
    if nginx_running:
        url = read_deploy_conf(config, owner_uid)["PUBLIC_HEALTH_URL"]
        probe = cmd(["curl", "-fsS", "--max-time", "5", url])
        if not re.search(r'"status"\s*:\s*"ready"', probe.stdout):
            raise RecoveryError("lifecycle public readiness failed")
    if lifecycle_release(config, owner_uid) != (release, digest):
        raise RecoveryError("release identity changed during lifecycle operation")
    schema_script = release / "apps/api/scripts/deploy-check-schema.mjs"
    if not schema_script.is_file() or not schema_script.stat().st_size or (
        run_schema_check(config, release, owner_uid, cmd).splitlines()[-1:] != ["SCHEMA_READY"]
    ):
        raise RecoveryError("lifecycle requires a verified compatible schema")
    phase("committing")
    lifecycle_strategy(config, chosen, owner_uid)
    unlink_pending_fsync(pending, state)
    return f"{'LIFECYCLE_RESTORED' if recover else 'LIFECYCLE_COMMITTED'} slot={chosen} sha={release.name}"


def lifecycle_command(config, lock_fd, operation, cmd=run):
    held_lock(lock_fd)
    owner_uid = int(config.get("owner_uid", 0))
    state = Path(config["d5_state_dir"])
    secure_directory(state, owner_uid)
    pending = Path(config["pending"])
    if pending != state / "pending":
        raise RecoveryError("invalid authoritative lifecycle pending path")
    strategy = configured_activation_strategy(config, owner_uid)
    if operation == "status":
        return f"LIFECYCLE_STATUS strategy={strategy} pending={pending.exists()}"
    for name in ("pending", "migration.pending", "recovery.pending", "pending.recovery"):
        if os.path.lexists(state / name):
            raise RecoveryError("D5 transaction already pending")
    journal = Path(config["install_journal"])
    if os.path.lexists(journal):
        secure_directory(journal.parent, owner_uid)
        secure_file(journal, owner_uid)
        if json.loads(journal.read_text())["phase"] not in {"committed", "rolled_back"}:
            raise RecoveryError("package installation remains pending")
    release, digest = lifecycle_release(config, owner_uid)
    if strategy == "native":
        source, target = "native", "blue"
    else:
        route = Path(config["active_route"]).resolve()
        source = next((slot for slot in ("blue", "green") if route == lifecycle_route(config, slot)), None)
        if source is None:
            raise RecoveryError("no committed active slot")
        target = "native"
    expected = {"adopt": "native", "fallback": "blue-green"}.get(operation)
    if expected and expected != strategy:
        raise RecoveryError("lifecycle command does not match the current strategy")
    disk = os.statvfs(config["release_root"])
    memory = re.search(r"(?m)^MemAvailable:\s+(\d+) kB$", Path("/proc/meminfo").read_text())
    if disk.f_bavail * disk.f_frsize < 6147483648 or disk.f_favail < 60000 or (
        not memory or int(memory[1]) < 1048576
    ):
        raise RecoveryError("insufficient capacity to overlap the lifecycle services")
    nginx = cmd([config["nginx_bin"], "-T", "-c", config["nginx_config"]])
    route = Path(config["active_route"])
    if not route.is_symlink() or route.resolve() != lifecycle_route(config, source) or any(
        directive not in nginx.stdout for directive in (
            f"include {route};", "proxy_pass http://nasj_api;", "proxy_pass http://nasj_web;"
        )
    ):
        raise RecoveryError("Nginx must already serve the source through the managed route include")
    secure_file(route.resolve(), owner_uid, 0o022)
    ports = lifecycle_ports(config, source)
    expected_route = (f"upstream nasj_api {{ server 127.0.0.1:{ports['api']}; }}\n"
                      f"upstream nasj_web {{ server 127.0.0.1:{ports['web']}; }}\n")
    if route.resolve().read_text() != expected_route:
        raise RecoveryError("source route does not match the private ports")
    cmd(["systemctl", "is-enabled", "--quiet", "nasj-bluegreen-recover.service"])
    for unit in (config["nginx_unit"], *lifecycle_units(source)):
        cmd(["systemctl", "is-active", "--quiet", unit])
    for slot in ("native", "blue", "green"):
        if slot != source and any(cmd(["systemctl", "is-active", "--quiet", unit], False).returncode == 0
                                  for unit in lifecycle_units(slot)):
            raise RecoveryError("unexpected active application service")
    for port in lifecycle_ports(config, target).values():
        if cmd(["ss", "-H", "-lnt", f"sport = :{port}"]).stdout.strip():
            raise RecoveryError("target lifecycle port is occupied")
    if not lifecycle_probe(config, source, cmd):
        raise RecoveryError("source lifecycle services are unhealthy")
    public = cmd(["curl", "-fsS", "--max-time", "5",
                  read_deploy_conf(config, owner_uid)["PUBLIC_HEALTH_URL"]])
    if not re.search(r'"status"\s*:\s*"ready"', public.stdout):
        raise RecoveryError("source public readiness failed")
    schema_script = release / "apps/api/scripts/deploy-check-schema.mjs"
    if not schema_script.is_file() or not schema_script.stat().st_size or (
        run_schema_check(config, release, owner_uid, cmd).splitlines()[-1:] != ["SCHEMA_READY"]
    ):
        raise RecoveryError("lifecycle requires a verified compatible schema")
    if operation == "preflight":
        return f"LIFECYCLE_PREFLIGHT_READY source={source} target={target} sha={release.name}"
    return lifecycle_transition(config, release, digest, source, target, owner_uid, cmd)


def recovery(config: dict, lock_fd: int, cmd=run,
             migration_observation: str | None = None) -> str:
    held_lock(lock_fd)
    owner_uid = int(config.get("owner_uid", 0))
    secure_directory(Path(config["d5_state_dir"]), owner_uid)

    # Resolve a package file transaction first. A deployment must not run with
    # a mixture of old and new recovery or activation executables.
    install_result = recover_installation(config, cmd)

    pending = Path(config["pending"])
    d5_state_dir = Path(config["d5_state_dir"])
    secure_directory(d5_state_dir, owner_uid)
    if pending.parent.resolve() != d5_state_dir.resolve():
        raise RecoveryError("D5 pending transaction is outside the authoritative state directory")
    if not pending.exists():
        if install_result != "clean":
            return "INSTALLATION_RECOVERED_NO_DEPLOYMENT_PENDING"
        return recover_active_slot(config, cmd, owner_uid)

    old_text, candidate_text, fields = read_pending(pending, owner_uid)
    if fields["phase"] in LIFECYCLE_PHASES:
        release, digest = lifecycle_release(config, owner_uid)
        source, target = fields["source_slot"], fields["target_slot"]
        if (source, target) not in {("native", "blue"), ("blue", "native"), ("green", "native")} or (
            old_text != str(release) or candidate_text != str(release) or
            fields["sha"] != release.name or fields["digest"] != f"sha256:{digest}"
        ):
            raise RecoveryError("lifecycle transaction does not match the committed release")
        if migration_observation is not None:
            raise RecoveryError("lifecycle recovery does not accept migration observations")
        # At boot Nginx is ordered after this unit. An explicit recovery
        # invocation can restart it if a maintenance cutover stopped it.
        nginx_running = not config.get("lifecycle_startup", False)
        if not nginx_running and cmd(
            ["systemctl", "is-active", "--quiet", config["nginx_unit"]], False
        ).returncode == 0:
            raise RecoveryError("Nginx is already active; run the manual D5 recovery command")
        return lifecycle_transition(config, release, digest, source, target, owner_uid, cmd,
                                    recover=True, nginx_running=nginx_running)
    if fields.get("phase") in MIGRATION_PHASES:
        return resolve_migration_phase(config, pending, old_text, candidate_text, fields,
                                       owner_uid, migration_observation, cmd, lock_fd)
    if fields.get("strategy") != "blue-green":
        raise RecoveryError("pending D5 transaction is not blue-green; operator recovery required")
    if Path(config.get("migration_pending", "/var/lib/nasj-deploy/migration.pending")).exists():
        raise RecoveryError("D5 migration remains pending; retaining transaction for operator review")

    release_root = Path(config["release_root"])
    secure_directory(release_root, owner_uid)
    root = release_root.resolve()
    old, candidate = Path(old_text), Path(candidate_text)
    sha, digest = fields["sha"], fields["digest"][7:]
    for label, path in (("old", old), ("candidate", candidate)):
        if path.parent.resolve() != root or path.is_symlink() or not path.is_dir():
            raise RecoveryError(f"{label} release path is outside the immutable D5 release root")
        secure_directory(path, owner_uid)
        secure_file(path / ".release.json", owner_uid, 0o022)
        secure_file(path / ".artifact-sha256", owner_uid, 0o022)
    old_manifest = json.loads((old / ".release.json").read_text())
    candidate_manifest = json.loads((candidate / ".release.json").read_text())
    old_digest = (old / ".artifact-sha256").read_text().strip()
    candidate_digest = (candidate / ".artifact-sha256").read_text().strip()
    if candidate.name != sha or candidate_manifest.get("sha") != sha or candidate_digest != digest:
        raise RecoveryError("candidate release identity or artifact digest differs from D5 transaction")
    if not DIGEST.fullmatch(candidate_digest):
        raise RecoveryError("candidate release digest is malformed")
    old_sha = old_manifest.get("sha", "bootstrap")
    if old_sha != "bootstrap" and not SHA.fullmatch(str(old_sha)):
        raise RecoveryError("old release manifest identity is malformed")
    if not DIGEST.fullmatch(old_digest):
        raise RecoveryError("old release artifact digest is malformed")
    if fields["migration"] == "approved_expand_contract":
        expected_approval = f"expand-contract {old_sha} sha256:{digest}"
        if fields.get("migration_approval") != expected_approval:
            raise RecoveryError("D5 migration approval does not bind old and candidate releases")

    # D5 itself accepts either its one-use provenance claim or its explicit
    # manual digest authorization. Recovery relies on those existing records;
    # it does not invent or require a separate receipt format.
    claims = Path(config.get("claims_dir", "/var/lib/nasj-deploy/provenance-claims"))
    if claims.exists():
        secure_directory(claims, owner_uid)
    claim = claims / sha / "digest"
    claim_ok = False
    if claim.exists():
        secure_file(claim, owner_uid, 0o077)
        claim_ok = claim.read_text().strip() == f"sha256:{digest}"
    auth_dir = Path(config.get("authorization_dir", "/etc/nasj/releases"))
    if auth_dir.exists():
        secure_directory(auth_dir, owner_uid)
    auth = auth_dir / sha
    auth_ok = False
    if auth.exists():
        # D5's existing manual digest authorizations are root-owned and may be
        # mode 0644 under /etc/nasj (directory mode 0711). Match D5's contract.
        secure_file(auth, owner_uid, 0o022)
        auth_ok = auth.read_text().strip() == f"sha256:{digest}"
    if not (claim_ok or auth_ok):
        raise RecoveryError("D5 provenance claim or manual digest authorization is missing")

    state = Path(config["d5_state_dir"])
    current_path, previous_path = state / "current", state / "previous"
    secure_directory(state, owner_uid)
    if current_path.exists():
        secure_file(current_path, owner_uid, 0o077)
    if previous_path.exists():
        secure_file(previous_path, owner_uid, 0o077)
    current = current_path.read_text().strip() if current_path.exists() else ""
    previous = previous_path.read_text().strip() if previous_path.exists() else ""
    old_identity = f"{old_manifest.get('sha', 'bootstrap')} {old_digest}"
    candidate_identity = f"{sha} {digest}"
    if current and current not in (old_identity, candidate_identity):
        raise RecoveryError("D5 current pointer matches neither release in pending transaction")
    if not current:
        raise RecoveryError("D5 current release pointer is missing; failing closed")
    if current == candidate_identity and previous and previous != old_text:
        raise RecoveryError("D5 previous pointer conflicts with pending transaction")

    current_link = Path(config.get("current_link", "/srv/nasj"))
    secure_directory(current_link.parent, owner_uid)
    if not current_link.is_symlink():
        raise RecoveryError("D5 canonical release link is missing or not a symlink")
    observed_release_link = current_link.resolve()
    if observed_release_link not in (old.resolve(), candidate.resolve()):
        raise RecoveryError("D5 canonical release link matches neither transaction release")

    def reconcile_release_link(target: Path) -> None:
        if target not in (old.resolve(), candidate.resolve()):
            raise RecoveryError("refusing to point D5 canonical release link outside transaction")
        if current_link.resolve() == target:
            return
        stage = Path(tempfile.mkdtemp(prefix=".nasj-recovery-switch.", dir=current_link.parent))
        try:
            link = stage / "current"
            link.symlink_to(target)
            os.replace(link, current_link)
            dfd = os.open(current_link.parent, os.O_DIRECTORY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        finally:
            stage.rmdir()

    routes, active = Path(config["routes_dir"]), Path(config["active_route"])
    secure_directory(routes, owner_uid)
    blue_route, green_route = routes / "routes.blue.conf", routes / "routes.green.conf"
    if not blue_route.is_file() or not green_route.is_file():
        raise RecoveryError("blue/green Nginx route definitions are missing")
    secure_file(blue_route, owner_uid, 0o022)
    secure_file(green_route, owner_uid, 0o022)
    if not active.is_symlink():
        raise RecoveryError("active Nginx route is not the expected D5 slot symlink")
    observed = active.resolve() if active.exists() else None
    slots = fields.get("active_slot"), fields.get("candidate_slot")
    if slots == (None, None):
        if observed == blue_route.resolve():
            slots = ("blue", "green")
        elif observed == green_route.resolve():
            slots = ("green", "blue")
        else:
            raise RecoveryError("cannot infer slots from actual Nginx route")
    if any(slot not in ("blue", "green") for slot in slots) or slots[0] == slots[1]:
        raise RecoveryError("invalid persisted slot identities")
    old_slot, new_slot = slots
    old_route, candidate_route = routes / f"routes.{old_slot}.conf", routes / f"routes.{new_slot}.conf"
    route_old, route_candidate = observed == old_route.resolve(), observed == candidate_route.resolve()
    if not (route_old or route_candidate):
        raise RecoveryError("active Nginx route is ambiguous; refusing traffic mutation")
    # Validate the actual include graph even after a crash between atomic route
    # replacement and Nginx reload.
    cmd([config["nginx_bin"], "-t", "-c", config["nginx_config"]])

    def active_unit(unit: str) -> bool:
        return cmd(["systemctl", "is-active", "--quiet", unit], False).returncode == 0

    def persist_transaction(fields_to_write: dict[str, str]) -> None:
        merged = dict(fields)
        merged.update(fields_to_write)
        lines = [old_text, candidate_text] + [f"{key}={value}" for key, value in merged.items()]
        atomic_write(pending, ("\n".join(lines) + "\n").encode())
        fields.update(fields_to_write)

    def nginx_child_identities() -> list[dict[str, int]]:
        if not active_unit(config.get("nginx_unit", "nginx.service")):
            return []
        try:
            master = int(Path(config.get("nginx_pid_file", "/run/nginx.pid")).read_text().strip())
        except (OSError, ValueError) as exc:
            raise RecoveryError("cannot identify Nginx master for bounded drain") from exc
        result = cmd(["ps", "-o", "pid=", "--ppid", str(master)], False)
        identities = []
        for value in result.stdout.split():
            if value.isdigit():
                ticks = proc_start_ticks(int(value))
                if ticks is not None:
                    identities.append({"pid": int(value), "start_ticks": ticks})
        return identities

    def drain_identity_alive(identity: dict[str, int], boot_id: str) -> bool:
        if boot_id != Path("/proc/sys/kernel/random/boot_id").read_text().strip():
            return False
        return proc_start_ticks(identity["pid"]) == identity["start_ticks"]

    def service_ready(slot: str) -> bool:
        ports = config["ports"][slot]
        units = (f"nasj-api@{slot}.service", f"nasj-web@{slot}.service")
        return all(active_unit(unit) for unit in units) and \
            cmd(["curl", "-fsS", "--max-time", "2", f"http://127.0.0.1:{ports['api']}/api/health/ready"], False).returncode == 0 and \
            cmd(["curl", "-fsS", "--max-time", "2", "-o", "/dev/null", f"http://127.0.0.1:{ports['web']}/"], False).returncode == 0

    def prepare_slot_env(slot: str, kinds: tuple[str, ...]) -> None:
        release = old if slot == old_slot else candidate if slot == new_slot else None
        if release is None:
            raise RecoveryError("cannot bind runtime environment to an authorized D5 release")
        env_dir = Path(config.get("slot_env_dir", "/run/nasj-bluegreen"))
        env_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        env_stat = env_dir.lstat()
        if not stat.S_ISDIR(env_stat.st_mode) or env_stat.st_uid != owner_uid or stat.S_IMODE(env_stat.st_mode) & 0o077:
            raise RecoveryError("blue-green runtime environment directory permissions are unsafe")
        for kind in kinds:
            values = [f"RUNTIME_ENV={config['runtime_env']}", f"RELEASE_PATH={release}"]
            if kind != "worker":
                values.append(f"{kind.upper()}_PORT={config['ports'][slot][kind]}")
            if kind == "web":
                values.append(f"API_INTERNAL_URL=http://127.0.0.1:{config['ports'][slot]['api']}")
            atomic_write(env_dir / f"{kind}-{slot}.env", ("\n".join(values) + "\n").encode())

    def ensure_ready(slot: str) -> None:
        prepare_slot_env(slot, ("api", "web"))
        if not active_unit(f"nasj-api@{slot}.service") or not active_unit(f"nasj-web@{slot}.service"):
            cmd(["systemctl", "start", f"nasj-api@{slot}.service", f"nasj-web@{slot}.service"])
        deadline = time.monotonic() + int(config.get("ready_timeout", 45))
        while time.monotonic() < deadline:
            if service_ready(slot):
                return
            time.sleep(0.25)
        raise RecoveryError(f"{slot} API/web private readiness failed; retaining D5 pending transaction")

    workers = [slot for slot in ("blue", "green") if active_unit(f"nasj-worker@{slot}.service")]
    legacy_worker = active_unit(config.get("legacy_worker_unit", "nasj-worker.service"))
    if len(workers) > 1 or (workers and legacy_worker):
        raise RecoveryError("singleton worker ownership is ambiguous; refusing to start or stop workers")
    worker_slot = workers[0] if workers else None

    def worker_protocol_compatible() -> bool:
        return bool(old_manifest.get("worker_protocol")) and old_manifest.get("worker_protocol") == candidate_manifest.get("worker_protocol")

    def restore_worker(slot: str) -> None:
        nonlocal worker_slot, legacy_worker
        wanted = f"nasj-worker@{slot}.service"
        other = "green" if slot == "blue" else "blue"
        if worker_slot == other:
            if not worker_protocol_compatible():
                raise RecoveryError("worker protocol compatibility is unproven; retaining pending transaction")
            cmd(["systemctl", "stop", f"nasj-worker@{other}.service"])
            if active_unit(f"nasj-worker@{other}.service"):
                raise RecoveryError("previous singleton worker did not stop")
            worker_slot = None
        if legacy_worker:
            if slot != old_slot:
                raise RecoveryError("legacy worker cannot own candidate release during blue-green finalization")
            return
        # Always ensure the active slot's worker environment file exists on disk
        # so systemd Restart=on-failure never fails if /run was purged earlier.
        prepare_slot_env(slot, ("worker",))
        if worker_slot is None:
            cmd(["systemctl", "start", wanted])
            if not active_unit(wanted):
                raise RecoveryError(f"{wanted} failed to acquire singleton ownership")
            worker_slot = slot
        if worker_slot != slot:
            raise RecoveryError("singleton worker owner does not match selected release")

    def reconcile_route(route: Path) -> None:
        route_changed = active.resolve() != route.resolve()
        if route_changed:
            tmp = active.with_name(f".routes.recovery.{os.getpid()}")
            tmp.unlink(missing_ok=True)
            tmp.symlink_to(route)
            os.replace(tmp, active)
        cmd([config["nginx_bin"], "-t", "-c", config["nginx_config"]])
        if active_unit(config.get("nginx_unit", "nginx.service")):
            if not route_changed:
                return
            if fields.get("recovery_drain_target") == str(route) and fields.get("recovery_drain_complete") == "true":
                return
            target_matches = fields.get("recovery_drain_target") == str(route)
            if target_matches and fields.get("recovery_drain_workers") and fields.get("recovery_drain_boot_id"):
                identities = json.loads(fields["recovery_drain_workers"])
                boot_id = fields["recovery_drain_boot_id"]
            else:
                identities = nginx_child_identities()
                boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
                persist_transaction({
                    "recovery_drain_target": str(route),
                    "recovery_drain_workers": json.dumps(identities, separators=(",", ":")),
                    "recovery_drain_boot_id": boot_id,
                    "recovery_drain_complete": "false",
                })
            try:
                # Call the already-running Nginx master directly. This service
                # is ordered Before=nginx.service during boot; asking systemd
                # to reload Nginx from inside that unit can wait on its own
                # ordering edge and deadlock the authoritative recovery.
                cmd([config["nginx_bin"], "-s", "reload", "-c", config["nginx_config"]])
            except Exception:
                # A failed reload leaves the old worker generation serving its
                # previous configuration. Stop it to avoid traffic to a slot
                # recovery has rejected; the selected route remains on disk.
                cmd(["systemctl", "stop", config.get("nginx_unit", "nginx.service")], False)
                raise
            timeout = min(30, max(0, int(config.get("drain_timeout", 30))))
            deadline = time.monotonic() + timeout
            while any(drain_identity_alive(identity, boot_id) for identity in identities) and time.monotonic() < deadline:
                time.sleep(min(0.2, max(0, deadline - time.monotonic())))
            if any(drain_identity_alive(identity, boot_id) for identity in identities):
                raise RecoveryError("bounded Nginx worker drain expired; old slot retained and D5 transaction remains pending")
            persist_transaction({"recovery_drain_complete": "true"})

    # Runtime state outranks the recorded phase. A ready candidate carrying
    # traffic and the sole worker is committed through D5's existing pointers.
    if route_candidate and service_ready(new_slot) and worker_slot == new_slot and not legacy_worker:
        if current not in (old_identity, candidate_identity):
            raise RecoveryError("cannot finalize candidate because D5 current pointer is inconsistent")
        prepare_slot_env(new_slot, ("api", "web", "worker"))
        reconcile_route(candidate_route)
        for unit in (f"nasj-api@{old_slot}.service", f"nasj-web@{old_slot}.service"):
            cmd(["systemctl", "stop", unit], False)
            if active_unit(unit):
                raise RecoveryError("old slot retirement did not complete; retaining D5 transaction")
        reconcile_release_link(candidate)
        atomic_write(previous_path, (old_text + "\n").encode())
        atomic_write(current_path, (candidate_identity + "\n").encode())
        if not (active.resolve() == candidate_route.resolve() and service_ready(new_slot) and active_unit(f"nasj-worker@{new_slot}.service")):
            raise RecoveryError("candidate postconditions changed before D5 finalization")
        pending.unlink()
        dfd = os.open(pending.parent, os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
        return "FINALIZED_D5_TRANSACTION"

    # Otherwise restore the old release. It must be independently runnable;
    # no database migration is reversed by this code.
    if candidate_manifest.get("rollback_compatible") is False:
        raise RecoveryError("INCOMPATIBLE_ROLLBACK_REJECTED: candidate release marks rollback_compatible=false; refusing rollback to old release")
    if fields["migration"] != "unchanged" and fields.get("migration_approval") != f"expand-contract {old_sha} sha256:{digest}":
        raise RecoveryError("INCOMPATIBLE_ROLLBACK_REJECTED: migration compatibility for rollback is not proven by D5 approval")
    if current == candidate_identity and candidate_manifest.get("rollback_compatible") is not True and fields["migration"] != "approved_expand_contract":
        raise RecoveryError("INCOMPATIBLE_ROLLBACK_REJECTED: candidate is current and rollback compatibility is not explicitly proven")
    old_schema_check = old / "apps/api/scripts/deploy-check-schema.mjs"
    if old_schema_check.is_file() and old_schema_check.stat().st_size > 0:
        try:
            run_schema_check(config, old, owner_uid, cmd, use_migration_env=False)
        except RecoveryError as exc:
            raise RecoveryError(f"INCOMPATIBLE_ROLLBACK_REJECTED: {exc}") from exc
    ensure_ready(old_slot)
    restore_worker(old_slot)
    reconcile_route(old_route)
    if not service_ready(old_slot) or active.resolve() != old_route.resolve():
        raise RecoveryError("old-slot route/readiness postconditions failed")
    for unit in (f"nasj-api@{new_slot}.service", f"nasj-web@{new_slot}.service"):
        cmd(["systemctl", "stop", unit], False)
        if active_unit(unit):
            raise RecoveryError("candidate slot retirement did not complete; retaining D5 transaction")
    if active_unit(f"nasj-worker@{new_slot}.service"):
        raise RecoveryError("candidate worker remains active after rollback")
    # D5 release pointers and pending record are updated only after rollback has
    # been observed. Preserve the failed candidate as previous for diagnostics.
    reconcile_release_link(old)
    atomic_write(previous_path, (candidate_text + "\n").encode())
    atomic_write(current_path, (old_identity + "\n").encode())
    if not service_ready(old_slot) or active.resolve() != old_route.resolve() or not (legacy_worker or active_unit(f"nasj-worker@{old_slot}.service")):
        raise RecoveryError("D5 rollback postconditions failed; pending transaction retained")
    pending.unlink()
    dfd = os.open(pending.parent, os.O_DIRECTORY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    return "ROLLED_BACK_D5_TRANSACTION"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="/etc/nasj/bluegreen/adapter.json")
    parser.add_argument("--lock", default="/var/lib/nasj-deploy/deploy.lock")
    parser.add_argument("--migration-observation", choices=MIGRATION_OBSERVATIONS)
    parser.add_argument("--lifecycle", choices=("status", "preflight", "adopt", "fallback"))
    parser.add_argument("--startup", action="store_true")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise RecoveryError("must run as root")
    config_path = Path(args.config)
    secure_file(config_path, 0, 0o077)
    config = json.loads(config_path.read_text())
    lock_path = Path(args.lock)
    if lock_path.is_symlink():
        raise RecoveryError("D5 deployment lock is a symlink")
    secure_directory(lock_path.parent, int(config.get("owner_uid", 0)))
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        if st.st_uid != int(config.get("owner_uid", 0)) or stat.S_IMODE(st.st_mode) & 0o077:
            raise RecoveryError("D5 deployment lock ownership or permissions are unsafe")
        config["lifecycle_adapter_path"] = str(config_path)
        config["lifecycle_startup"] = args.startup
        if args.lifecycle:
            print(lifecycle_command(config, fd, args.lifecycle))
        else:
            print(recovery(config, fd, migration_observation=args.migration_observation))
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        main()
    except (RecoveryError, OSError, ValueError, KeyError, json.JSONDecodeError, subprocess.SubprocessError) as error:
        print(f"D5_RECOVERY_FAILED: {error}", file=sys.stderr)
        raise SystemExit(1)
