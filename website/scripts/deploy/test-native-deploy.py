#!/usr/bin/env python3
"""Fault-inject the real deployment helper in a temporary, unprivileged sandbox."""

import fcntl
import hashlib
import io
import json
import os
import pwd
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEW, OLD = "a" * 40, "b" * 40
NODE = subprocess.check_output(["which", "node"], text=True).strip()
VERSION = subprocess.check_output([NODE, "--version"], text=True).strip()


def archive(extra=None, sha=NEW):
    stream = io.BytesIO()
    files = {
        ".release.json": json.dumps(
            {"sha": sha, "node": VERSION, "platform": "linux", "arch": "x64", "worker_protocol": "v1"}
        ),
        "apps/api/dist/main.js": "",
        "apps/api/dist/jobs/main.js": "",
        "apps/api/scripts/deploy-check-schema.mjs": "",
        "apps/api/prisma.config.ts": "",
        "apps/api/node_modules/prisma/build/index.js": "",
        "apps/web/node_modules/next/dist/bin/next": "",
        "apps/web/.next/BUILD_ID": "test",
    }
    files.update(extra or {})
    with tarfile.open(fileobj=stream, mode="w:gz") as bundle:
        for name, content in files.items():
            item = tarfile.TarInfo(name)
            data = content.encode()
            item.size = len(data)
            bundle.addfile(item, io.BytesIO(data))
    return stream.getvalue()


def case(
    failure="", schema="0", approval=False, backup=False, payload=None, success=False, attested=False
):
    data = payload if payload is not None else archive()
    digest = hashlib.sha256(data).hexdigest()
    with tempfile.TemporaryDirectory(prefix="nasj-deploy-test-") as scratch:
        root = Path(scratch)
        for name in [
            "bin",
            "config/approvals",
            "config/releases",
            "releases/legacy",
            "state",
            "state/logs",
            "state/provenance-claims",
        ]:
            (root / name).mkdir(parents=True)
        (root / "current").symlink_to(root / "releases/legacy")
        (root / "releases/legacy/.release.json").write_text(
            json.dumps({"sha": OLD, "node": VERSION, "worker_protocol": "v1"})
        )
        (root / "state/current").write_text("original\n")
        user = pwd.getpwuid(os.getuid()).pw_name
        (root / "config/deploy.conf").write_text(f"""RELEASE_ROOT={root}/releases
CURRENT_LINK={root}/current
RUNTIME_ENV={root}/runtime.env
MIGRATION_ENV={root}/migration.env
RUNTIME_USER={user}
MIGRATION_USER={user}
NODE_BIN={NODE}
PUBLIC_HEALTH_URL=https://nasj.example.com/api/health/ready
LEGACY_SHA={OLD}
{"ACTIVATION_STRATEGY=blue-green" if failure.startswith("bluegreen") else ""}
""")
        (root / "state").chmod(0o700)
        (root / "state/logs").chmod(0o700)
        (root / "state/provenance-claims").chmod(0o700)
        if attested:
            (root / "config/enable-attested").touch(mode=0o600)
            verifier = root / "verifier"
            verifier.write_text("#!/bin/sh\n[ \"$1\" = --main-head ] && [ \"$FAILURE\" = main-head ] && exit 44\nexit 0\n")
            verifier.chmod(0o755)
        (root / "config").chmod(0o711)
        (root / "config/deploy.conf").chmod(0o600)
        (root / "releases").chmod(0o755)
        scripts = {
            "chown": "#!/bin/sh\nexit 0\n",
            "df": "#!/bin/sh\n[ \"$FAILURE\" = df ] && exit 42\nexec /bin/df \"$@\"\n",
            "mv": """#!/bin/sh
previous= last= first=
for arg in "$@"; do previous=$last; last=$arg; done
case "$FAILURE:$previous" in
  claim-before-publish:*/.claim-*) exit 55;;
esac
if [ "$last" = "$PENDING" ] && grep -qx 'phase=migration_complete' "$previous"; then touch "$MIGRATION_COMPLETE"; fi
exec /bin/mv "$@"
""",
            "sync": """#!/bin/sh
last=
for arg in "$@"; do last=$arg; done
case "$FAILURE:$last" in
  before-d5:*pending.tmp) exit 66;;
  during-claim-persist:*/digest) exit 67;;
  after-claim-persist:*/provenance-claims) exit 68;;
esac
if [ "$last" = "$(dirname "$PENDING")" ] && [ "$FAILURE" = after-d5-before-claim ] && grep -qx 'phase=migration_running' "$PENDING"; then /usr/bin/sync "$@" || exit; kill -TERM "$PPID"; exit 143; fi
if [ "$last" = "$(dirname "$PENDING")" ] && [ "$FAILURE" = after-activation-d5-before-claim ] && grep -qx 'phase=activating' "$PENDING"; then /usr/bin/sync "$@" || exit; kill -TERM "$PPID"; exit 143; fi
if [ "$last" = "$(dirname "$PENDING")" ] && [ "$FAILURE" = after-migration-complete-before-activation ] && grep -qx 'phase=migration_complete' "$PENDING"; then /usr/bin/sync "$@" || exit; kill -TERM "$PPID"; exit 143; fi
exec /usr/bin/sync "$@"
""",
            "systemctl": """#!/bin/sh
printf '%s\n' "$*" >> "$CALLS"
if [ "$FAILURE" = interrupted ] && [ "$1" = restart ] && [ "$(readlink "$LIVE")" = "$NEW_RELEASE" ]; then kill -TERM "$PPID"; fi
if [ "$FAILURE" = restart ] && [ "$1" = restart ] && [ "$(readlink "$LIVE")" = "$NEW_RELEASE" ]; then exit 1; fi
exit 0
""",
            "curl": """#!/bin/sh
if [ "$FAILURE" = public ] && [ "$(readlink "$LIVE")" = "$NEW_RELEASE" ] && [ "${*#*https://}" != "$*" ]; then exit 1; fi
printf '{"status":"ready"}\n'
""",
            "runuser": """#!/bin/sh
printf '%s\n' "$*" >> "$CALLS"
case "$*" in
  *deploy-check-schema.mjs*)
    if [ -e "$MIGRATED" ]; then
      grep -qx 'phase=migration_running' "$PENDING" || exit 91
      exit 0
    fi
    exit "$SCHEMA";;
  *'migrate deploy'*)
    grep -qx 'phase=migration_running' "$PENDING" || exit 92
    [ "$FAILURE" = migration ] && exit 1
    [ "$FAILURE" = after-claim-before-migration ] && exit 77
    [ "$FAILURE" = migration-after-effect ] && touch "$MIGRATED" && exit 78
    touch "$MIGRATED";;
  *--status*) if [ "$FAILURE" = worker ] && [ "$(readlink "$LIVE")" = "$NEW_RELEASE" ]; then exit 1; fi;;
esac
exit 0
""",
        }
        for name, script in scripts.items():
            path = root / "bin" / name
            path.write_text(script)
            path.chmod(0o755)
        adapter = root / "adapter"
        adapter.write_text("""#!/bin/sh
[ "$FAILURE" = bluegreen-before-route ] && exit 81
ln -s "$GREEN_ROUTE" "$ACTIVE_ROUTE.tmp" && mv -Tf "$ACTIVE_ROUTE.tmp" "$ACTIVE_ROUTE" || exit 82
[ "$FAILURE" = bluegreen-after-route ] && exit 83
exit 0
""")
        adapter.chmod(0o755)
        if failure != "unauthorized":
            (root / "config/releases" / NEW).write_text(f"sha256:{digest}\n")
        if approval:
            approval_text = f"expand-contract {OLD} sha256:{digest}"
            if failure == "invalid-approval":
                approval_text = f"expand-contract {OLD} sha256:{'0' * 64}"
            approval_path = root / "config/approvals" / NEW
            approval_path.write_text(approval_text)
            approval_path.chmod(0o600)
        if backup:
            path = root / "config/backup-before-migrate"
            path.write_text(
                "#!/bin/sh\nexit " + ("42" if failure == "invalid-backup" else "1" if failure == "backup" else "0") + "\n"
            )
            path.chmod(0o755)
        env = {
            **os.environ,
            "PATH": f"{root}/bin:" + os.environ["PATH"],
            "NASJ_CONFIG_DIR": "/tmp/attacker-config",
            "NASJ_STATE_DIR": "/tmp/attacker-state",
            "NASJ_LOG_DIR": "/tmp/attacker-log",
            "NASJ_EXTRACTOR": "/tmp/attacker-extractor",
            "CALLS": str(root / "calls"),
            "LIVE": str(root / "current"),
            "NEW_RELEASE": str(root / "releases" / NEW),
            "MIGRATED": str(root / "migrated"),
            "PENDING": str(root / "state/pending"),
            "MIGRATION_COMPLETE": str(root / "migration-complete-observed"),
            "FAILURE": failure,
            "SCHEMA": schema,
        }
        supplied_digest = "0" * 64 if failure == "checksum" else digest
        helper = root / "deploy-test.sh"
        source = (HERE / "deploy.sh").read_text()
        source = (
            source.replace("/etc/nasj", str(root / "config"))
            .replace("/var/lib/nasj-deploy", str(root / "state"))
            .replace(
                "/usr/local/libexec/nasj-extract-release.py",
                str(HERE / "extract-release.py"),
            )
            .replace("/usr/local/sbin/nasj-deploy", str(helper))
            .replace("/usr/local/libexec/nasj-verify-release-provenance", str(root / "verifier"))
            .replace("/usr/local/libexec/nasj-bluegreen-activate", str(adapter))
        )
        source = source.replace(
            "for trusted_path in / /etc /var /var/lib /usr /usr/local /usr/local/libexec /usr/local/sbin;",
            "for trusted_path in;",
        )
        # The sandbox has its own owner and mock executables.
        source = source.replace("export PATH=/usr/sbin:/usr/bin:/sbin:/bin", "")
        source = source.replace("== 0:755", f"== {os.getuid()}:755")
        source = source.replace("== 0:700", f"== {os.getuid()}:700")
        source = source.replace("== 0 &&", f"== {os.getuid()} &&")
        source = source.replace('stat -c \'%u\' "$authorization") != 0', f'stat -c \'%u\' "$authorization") != {os.getuid()}')
        source = source.replace("== 0:0:700", f"== {os.getuid()}:{os.getgid()}:700")
        source = source.replace('[[ $trusted_path != / ]]', f'[[ $trusted_path != "{root}" ]]')
        source = source.replace("== 0:0:755", f"== {os.getuid()}:{os.getgid()}:755")
        source = source.replace("== 0:0:600", f"== {os.getuid()}:{os.getgid()}:600")
        source = source.replace("!= 0:0:755", f"!= {os.getuid()}:{os.getgid()}:755")
        source = source.replace("!= 0:0:600", f"!= {os.getuid()}:{os.getgid()}:600")
        (root).chmod(0o755)
        if failure == "insecure-log":
            (root / "state/logs").chmod(0o775)
        if failure == "insecure-state":
            (root / "state").chmod(0o775)
        if failure == "log-symlink":
            (root / "state/logs").rmdir()
            (root / "state/logs").symlink_to(root / "releases")
        if failure == "log-budget":
            with (root / "state/logs/retained.log").open("wb") as log:
                log.truncate(62914560)
        if failure == "low-disk":
            (root / "config/deploy.conf").write_text(
                (root / "config/deploy.conf").read_text() + "MIN_DEPLOY_FREE_BYTES=999999999999999\n"
            )
        if failure == "low-inodes":
            (root / "config/deploy.conf").write_text(
                (root / "config/deploy.conf").read_text() + "MIN_DEPLOY_INODES_EXTRACT=999999999999\n"
            )
        if failure.startswith("bluegreen"):
            routes = root / "config/blue-green/routes"
            routes.mkdir(parents=True)
            blue, green = routes / "routes.blue.conf", routes / "routes.green.conf"
            blue.touch(); green.touch()
            active = root / "config/blue-green/routes.active.conf"
            active.symlink_to(blue)
            env.update({"ACTIVE_ROUTE": str(active), "GREEN_ROUTE": str(green)})
        source = source.replace("flock -w 900", "flock -w 0")
        helper.write_text(source)
        if failure == "pending":
            (root / "state/pending").write_text("unfinished")
        lock = (root / "state/deploy.lock").open("w")
        if failure == "concurrent":
            fcntl.flock(lock, fcntl.LOCK_EX)
        command = ["bash", str(helper), NEW, "sha256:" + supplied_digest]
        if attested: command.append("--attested")
        result = subprocess.run(
            command,
            check=False,
            input=data,
            capture_output=True,
            env=env,
        )
        lock.close()
        if failure == "authorization-retry":
            claim = root / "state/provenance-claims" / NEW
            assert result.returncode != 0
            assert b"MIGRATION_AUTHORIZATION_REQUIRED" in result.stdout + result.stderr
            assert not claim.exists(), "preflight rejection must not consume provenance"
            assert not (root / "state/pending").exists()
            assert "migrate deploy" not in (root / "calls").read_text()

            approval_path = root / "config/approvals" / NEW
            approval_path.write_text(f"expand-contract {OLD} sha256:{digest}")
            approval_path.chmod(0o600)
            backup_helper = root / "config/backup-before-migrate"
            backup_helper.write_text("#!/bin/sh\nexit 0\n")
            backup_helper.chmod(0o755)
            result = subprocess.run(
                command,
                check=False,
                input=data,
                capture_output=True,
                env={**env, "FAILURE": ""},
            )
            assert result.returncode == 0, result.stdout + result.stderr
            assert claim.is_dir()
            approval = True
            backup = True
            success = True
        if failure == "pending":
            assert b"RECOVERY_REQUIRED" in result.stdout
        combined = result.stdout + result.stderr
        if not success:
            assert b"DEPLOY_STAGE_FAILED stage=" in combined, combined.decode()
            for line in combined.splitlines():
                if b"DEPLOY_STAGE_FAILED" in line:
                    assert re.fullmatch(rb"DEPLOY_STAGE_FAILED stage=[a-z0-9_]+ status=[0-9]+", line), line
            assert b"postgres://" not in combined and b"DATABASE_URL=" not in combined
        if schema == "10" and not approval:
            assert b"MIGRATION_AUTHORIZATION_REQUIRED" in combined
        if failure == "invalid-approval":
            assert b"MIGRATION_AUTHORIZATION_INVALID" in combined
        if failure == "missing-backup":
            assert b"MIGRATION_BACKUP_UNAVAILABLE" in combined
        if failure == "backup":
            assert b"MIGRATION_BACKUP_FAILED status=1" in combined
        if failure == "invalid-backup":
            assert b"MIGRATION_BACKUP_FAILED status=42" in combined
        if schema == "11":
            assert b"INCOMPATIBLE_ROLLBACK_REJECTED" in combined
        if failure == "low-disk":
            assert b"INSUFFICIENT_DEPLOY_STORAGE" in combined
        if failure == "low-inodes":
            assert b"INSUFFICIENT_DEPLOY_INODES" in combined
        if failure == "df":
            assert b"DEPLOY_STEP_FAILED line=" in combined
            assert b"status=42" in combined
        if failure == "concurrent":
            assert b"DEPLOY_LOCK_TIMEOUT" in result.stdout
        if failure in {"before-d5", "main-head"}:
            assert not (root / "state/pending").exists()
            assert not (root / "state/provenance-claims" / NEW).exists()
        if failure in {"after-d5-before-claim", "claim-before-publish", "during-claim-persist"}:
            assert (root / "state/pending").exists()
            assert "phase=migration_running" in (root / "state/pending").read_text()
            assert not (root / "state/provenance-claims" / NEW).exists()
        if failure == "after-activation-d5-before-claim":
            assert (root / "state/pending").exists()
            assert "phase=activating" in (root / "state/pending").read_text()
            assert not (root / "state/provenance-claims" / NEW).exists()
        if failure in {"after-claim-persist", "after-claim-before-migration", "migration-after-effect"}:
            assert (root / "state/pending").exists()
            assert (root / "state/provenance-claims" / NEW / "digest").read_text() == f"sha256:{digest}\n"
        if failure == "after-claim-before-migration":
            assert not (root / "migrated").exists()
        if failure == "migration-after-effect":
            assert (root / "migrated").exists(), "injected migration may have committed before interruption"
        if failure in {"after-claim-before-migration", "migration-after-effect"}:
            assert (root / "calls").read_text().count("migrate deploy") == 1
        if failure == "after-migration-complete-before-activation":
            assert (root / "state/pending").exists()
            assert "phase=migration_complete" in (root / "state/pending").read_text()
            assert (root / "migrated").exists()
            assert (root / "calls").read_text().count("migrate deploy") == 1
        if failure.startswith("bluegreen"):
            assert (root / "state/pending").exists()
        assert (result.returncode == 0) == success, (
            f"rc={result.returncode}\n"
            + result.stdout.decode()
            + result.stderr.decode()
        )
        calls = (root / "calls").read_text() if (root / "calls").exists() else ""
        if failure in {"invalid-approval", "missing-backup", "backup", "invalid-backup"} or (schema == "10" and not approval):
            assert "migrate deploy" not in calls
        if schema == "10" and approval and backup and failure == "migration":
            pending = root / "state/pending"
            assert pending.is_file()
            assert "phase=migration_running\n" in pending.read_text()
            assert "migration=approved_expand_contract\n" in pending.read_text()
        if schema == "10" and approval and backup and success:
            assert (root / "migration-complete-observed").is_file()
        if success:
            assert (root / "current").resolve() == root / "releases" / NEW
            assert (root / "state/current").read_text().startswith(NEW)
            assert (root / "state/previous").read_text().strip() == str(
                root / "releases/legacy"
            )
        else:
            assert (root / "current").resolve() == root / "releases/legacy"
            assert (root / "state/current").read_text() == "original\n"
            if failure in ["restart", "public", "worker", "interrupted"]:
                assert "ROLLBACK_READY" in result.stdout.decode(), (
                    result.stdout.decode()
                )
            else:
                assert "stop nasj-worker" not in calls
        if attested:
            claim = root / "state/provenance-claims" / NEW
            preflight_rejections = {
                "backup",
                "invalid-approval",
                "invalid-backup",
                "missing-backup",
                "main-head",
                "before-d5",
                "after-d5-before-claim",
                "after-activation-d5-before-claim",
                "claim-before-publish",
                "during-claim-persist",
                "payload-mismatch",
            }
            if failure == "concurrent" or (
                not success
                and (failure in preflight_rejections or (schema == "10" and not approval))
            ):
                assert not claim.exists()
            else:
                assert (claim / "digest").read_text() == f"sha256:{digest}\n"
                if (root / "state/pending").exists():
                    replay = subprocess.run(command, input=data, capture_output=True, env=env)
                    assert replay.returncode and b"RECOVERY_REQUIRED" in replay.stdout
                    assert (claim / "digest").read_text() == f"sha256:{digest}\n"
                else:
                    replay = subprocess.run(command, input=data, capture_output=True, env=env)
                if success:
                    assert replay.returncode == 0 and b"DEPLOY_ALREADY_CURRENT" in replay.stdout
                elif not (root / "state/pending").exists():
                    assert replay.returncode and b"PROVENANCE_REPLAY_REJECTED" in replay.stdout
                if failure == "interrupted":
                    # A human's separately authorized exact-digest recovery can
                    # retry; it cannot remove the automatic claim.
                    recovered = subprocess.run(command[:-1], input=data, capture_output=True,
                                               env={**env, "FAILURE":""})
                    assert recovered.returncode == 0, recovered.stdout
                    assert claim.is_dir()
            if failure in {"before-d5", "main-head"}:
                retry = subprocess.run(command, input=data, capture_output=True,
                                      env={**env, "FAILURE": ""})
                assert retry.returncode == 0, retry.stdout + retry.stderr
        print(
            "PASS",
            failure
            or (
                "approved migration"
                if schema == "10" and success
                else "schema " + schema
            ),
            success,
        )


case(success=True)
case(success=True, attested=True)
case(failure="concurrent", attested=True)
case(failure="interrupted", attested=True)
case(failure="worker", attested=True)
case(failure="public", attested=True)
case(schema="10", failure="authorization-retry", attested=True)
case(schema="10", approval=True, backup=True, failure="backup", attested=True)
case(schema="10", approval=True, backup=True, failure="migration")
case(schema="10", approval=True, backup=True, success=True)
case(failure="before-d5", attested=True)
case(failure="after-activation-d5-before-claim", attested=True)
for fault in [
    "main-head",
    "before-d5",
    "after-d5-before-claim",
    "claim-before-publish",
    "during-claim-persist",
    "after-claim-persist",
    "after-claim-before-migration",
    "migration-after-effect",
    "after-migration-complete-before-activation",
]:
    case(schema="10", approval=True, backup=True, failure=fault, attested=True)
for fault in ["bluegreen-before-route", "bluegreen-after-route"]:
    case(failure=fault, success=False, attested=True)
case(schema="10", approval=True, failure="invalid-approval")
case(schema="10", approval=True, failure="missing-backup", attested=True)
case(schema="10", approval=True, backup=True, failure="invalid-backup", attested=True)
for fault in [
    "checksum",
    "unauthorized",
    "restart",
    "public",
    "worker",
    "interrupted",
    "pending",
    "concurrent",
    "insecure-log",
    "insecure-state",
    "log-symlink",
    "log-budget",
    "low-disk",
    "low-inodes",
    "df",
]:
    case(failure=fault)
case(schema="1")
case(schema="11")
case(schema="10", attested=True)
case(schema="10", approval=True)
case(schema="10", approval=True, backup=True, failure="backup")
case(schema="10", approval=True, backup=True, failure="migration")
case(schema="10", approval=True, backup=True, success=True)
case(failure="payload-mismatch", payload=archive(sha=OLD), attested=True)
case(payload=archive({"../escape": "bad"}))
case(payload=archive({"apps/api/.env": "bad"}))
# The SSH boundary rejects shell metacharacters before calling sudo.
for command in [
    "",
    "bash",
    f"deploy {NEW} sha256:{'c' * 64}; id",
    f"deploy {NEW} latest",
]:
    result = subprocess.run(
        ["bash", str(HERE / "ssh-command.sh")],
        check=False,
        env={**os.environ, "SSH_ORIGINAL_COMMAND": command},
        capture_output=True,
    )
    assert result.returncode != 0
print("PASS forced SSH command rejection")
