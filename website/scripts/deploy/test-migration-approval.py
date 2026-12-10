#!/usr/bin/env python3
"""Fault-inject the real migration approval helper in a temporary, unprivileged sandbox.

migration-approval.sh is the only code that writes production migration approvals, and
migration-operator-ssh-command.sh is the only way in. Every gate they claim is exercised here with
stubbed system tools and no credentials: provenance and run binding, the active release, the exact
pending migration set, a fresh backup with matching receipts, a single-use approval and audit record,
the deployment lock, and the separation of the inspect and authorize identities.
"""

import contextlib
import fcntl
import hashlib
import io
import json
import os
import pwd
import stat
import subprocess
import tarfile
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEW, OLD = "a" * 40, "b" * 40
RUN, ATTEMPT, ARTIFACT, APPROVAL_RUN = "987654", "2", "55", "987655"
PENDING = ["20261206190000_assistant_uploads", "20261207120000_artisane_login"]
NODE = subprocess.check_output(["which", "node"], text=True).strip()
VERSION = subprocess.check_output([NODE, "--version"], text=True).strip()
UID, GID = os.getuid(), os.getgid()
BACKUP_LINE = f"NASJ_BACKUP_READY id=B1 release={NEW}\n"


def archive(sha=NEW):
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
    with tarfile.open(fileobj=stream, mode="w:gz") as bundle:
        for name, content in files.items():
            item = tarfile.TarInfo(name)
            data = content.encode()
            item.size = len(data)
            bundle.addfile(item, io.BytesIO(data))
    return stream.getvalue()


SCHEMA = {
    "pending": ("".join(f"SCHEMA_PENDING name={n}\n" for n in PENDING) + f"SCHEMA_PENDING count={len(PENDING)}\n", 10),
    "ready": ("SCHEMA_READY\n", 0),
    "failed": ("SCHEMA_CHECK_FAILED: inspect migration history privately\n", 1),
    "inconsistent-pending": ("SCHEMA_PENDING count=2\n", 10),
    "inconsistent-ready": ("SCHEMA_PENDING name=surprise\nSCHEMA_READY\n", 0),
    "bad-name": ("SCHEMA_PENDING name=bad name\nSCHEMA_PENDING count=1\n", 10),
}
DEFAULTS = dict(
    operation="authorize", schema="pending", verifier="ok", active=OLD, old=OLD, expected=None,
    approval_exists=False, audit_exists=False, backup="ok", receipts="ok", d5_pending=False,
    lock=None, bundle=None, actor="release-bot", args=None, repeat=False,
)


@contextlib.contextmanager
def sandbox(**options):
    opt = {**DEFAULTS, **options}
    data = opt["bundle"] if opt["bundle"] is not None else archive()
    digest = hashlib.sha256(data).hexdigest()
    with tempfile.TemporaryDirectory(prefix="nasj-migration-approval-test-") as scratch:
        root = Path(scratch)
        for name in ("bin", "config/approvals", "state/staged", "releases/legacy", "backup"):
            (root / name).mkdir(parents=True)
        (root / "current").symlink_to(root / "releases/legacy")
        (root / "releases/legacy/.release.json").write_text(json.dumps({"sha": opt["active"], "node": VERSION}))
        (root / "config/deploy.conf").write_text(
            f"RELEASE_ROOT={root}/releases\nCURRENT_LINK={root}/current\nRUNTIME_ENV={root}/runtime.env\n"
            f"RUNTIME_USER={pwd.getpwuid(UID).pw_name}\nNODE_BIN={NODE}\n"
        )
        (root / "config/deploy.conf").chmod(0o600)
        (root / "config").chmod(0o711)
        (root / "config/approvals").chmod(0o700)
        (root / "state").chmod(0o700)
        (root / "state/staged").chmod(0o700)
        (root / "releases").chmod(0o755)

        (root / "schema.out").write_text(SCHEMA[opt["schema"]][0])
        for name, script in {
            "bin/runuser": """#!/bin/sh
# Record who could reach the script: every directory down to RELEASE_ROOT, then the file itself.
for script; do :; done
printf '%s\\n' "$script" > "$RUNUSER_PATH"
: > "$RUNUSER_MODES"
dir=$(dirname "$script")
while :; do
  printf '%s %s\\n' "$(stat -c %a "$dir")" "$dir" >> "$RUNUSER_MODES"
  [ "$dir" = "$SANDBOX_RELEASES" ] || [ "$dir" = / ] && break
  dir=$(dirname "$dir")
done
printf '%s %s\\n' "$(stat -c %a "$script")" "$script" >> "$RUNUSER_MODES"
cat "$SCHEMA_OUT"
exit "$SCHEMA_STATUS"
""",
            "verifier": """#!/bin/sh
[ "$3" = "$EXPECT_DIGEST" ] && [ "$2" = "$EXPECT_SHA" ] || exit 9
case "$VERIFIER" in
  reject) echo CREDENTIAL_REJECTED >&2; exit 1;;
  binding) attempt=99;;
  *) attempt=$ATTEMPT;;
esac
echo "Verified provenance, signed artifact binding and prerequisite CI for $2 (run $RUN, attempt $attempt, artifact $ARTIFACT)"
""",
        }.items():
            (root / name).write_text(script)
            (root / name).chmod(0o755)

        hook_bodies = {
            "ok": f'echo "$1" >> "$HOOK_CALLS"\nprintf "%s" "{BACKUP_LINE}"\n',
            "fail": 'echo "$1" >> "$HOOK_CALLS"\nexit 1\n',
            "no-receipt": 'echo "$1" >> "$HOOK_CALLS"\necho finished\n',
            "not-executable": 'exit 0\n',
        }
        if opt["backup"] in hook_bodies:
            hook = root / "config/backup-before-migrate"
            hook.write_text("#!/bin/sh\n" + hook_bodies[opt["backup"]])
            hook.chmod(0o644 if opt["backup"] == "not-executable" else 0o755)

        receipt = {"id": "B1", "release": NEW, "sha256": "d" * 64, "evidence": "NASJ_EVIDENCE:1:2:" + "a" * 32 + ":" + "b" * 32}
        offsite = {**receipt, "neon_database": "nasj-production"}
        mode = opt["receipts"]
        if mode == "local-release":
            receipt["release"] = OLD
        if mode == "local-id":
            receipt["id"] = "B0"
        if mode == "offsite-release":
            offsite["release"] = OLD
        if mode == "offsite-no-neon":
            del offsite["neon_database"]
        if mode == "unprefixed-evidence":
            # backup.sh writes NASJ_EVIDENCE:...; a bare evidence value is not a real receipt.
            receipt["evidence"] = offsite["evidence"] = receipt["evidence"].removeprefix("NASJ_EVIDENCE:")
        for name, content, skip in (
            ("latest", receipt, mode == "missing"),
            ("latest-offsite", offsite, mode in {"missing", "offsite-missing"}),
        ):
            if not skip:
                path = root / "backup" / name
                path.write_text(json.dumps(content))
                path.chmod(0o644 if mode == "insecure-mode" else 0o600)

        approval = root / "config/approvals" / NEW
        audit_dir = root / "state/migration-approvals"
        if opt["d5_pending"]:
            (root / "state/pending").write_text("unfinished")
        if opt["approval_exists"]:
            approval.write_text("existing approval\n")
            approval.chmod(0o600)
        if opt["audit_exists"]:
            audit_dir.mkdir(mode=0o700)
            (audit_dir / f"{NEW}.json").write_text("{}\n")

        source = (HERE / "migration-approval.sh").read_text()
        for old, new in (
            ("/etc/nasj", f"{root}/config"),
            ("/var/lib/nasj-deploy", f"{root}/state"),
            ("/var/lib/nasj-backup", f"{root}/backup"),
            ("/usr/local/libexec/nasj-verify-release-provenance", f"{root}/verifier"),
            ("/usr/local/libexec/nasj-extract-release.py", str(HERE / "extract-release.py")),
            ("export PATH=/usr/sbin:/usr/bin:/sbin:/bin", ""),
            ("$EUID == 0", f"$EUID == {UID}"),
            ("== 0:0:755", f"== {UID}:{GID}:755"),
            ("== 0:0:700", f"== {UID}:{GID}:700"),
            ("== 0:0:600", f"== {UID}:{GID}:600"),
            ("== 0:755", f"== {UID}:755"),
            ("== 0:711", f"== {UID}:711"),
            ("== 0:600", f"== {UID}:600"),
            ("install -d -o root -g root -m 0700", "install -d -m 0700"),
            ("flock -s -w 60 9", "flock -s -w 0 9"),
            ("flock -w 900 9", "flock -w 0 9"),
        ):
            assert old in source, f"sandbox rewrite no longer matches the helper: {old}"
            source = source.replace(old, new)
        helper = root / "helper.sh"
        helper.write_text(source)

        expected = opt["expected"] if opt["expected"] is not None else ",".join(PENDING)
        arguments = [opt["operation"], NEW, digest, RUN, ATTEMPT, ARTIFACT]
        if opt["operation"] == "authorize":
            arguments += [opt["old"], expected, opt["actor"], APPROVAL_RUN]
        if opt["args"] is not None:
            arguments = opt["args"]
        env = {
            **os.environ, "PATH": f"{root}/bin:" + os.environ["PATH"],
            "SCHEMA_OUT": str(root / "schema.out"), "SCHEMA_STATUS": str(SCHEMA[opt["schema"]][1]),
            "VERIFIER": opt["verifier"], "RUN": RUN, "ATTEMPT": ATTEMPT, "ARTIFACT": ARTIFACT,
            "EXPECT_DIGEST": digest, "EXPECT_SHA": NEW, "HOOK_CALLS": str(root / "hook-calls"),
            "SANDBOX_RELEASES": str(root / "releases"), "RUNUSER_PATH": str(root / "runuser-path"),
            "RUNUSER_MODES": str(root / "runuser-modes"),
        }

        def run():
            lock = (root / "state/deploy.lock").open("w")
            if opt["lock"] == "exclusive":
                fcntl.flock(lock, fcntl.LOCK_EX)
            elif opt["lock"] == "shared":
                fcntl.flock(lock, fcntl.LOCK_SH)
            try:
                return subprocess.run(["bash", str(helper), *arguments], input=data, capture_output=True,
                                      env=env, check=False)
            finally:
                lock.close()

        first = run()
        box = types.SimpleNamespace(
            result=first, out=first.stdout.decode(), err=first.stderr.decode(), root=root, digest=digest,
            approval=approval, audit=audit_dir / f"{NEW}.json", again=None,
        )
        if opt["repeat"]:
            second = run()
            box.again = types.SimpleNamespace(result=second, out=second.stdout.decode(), err=second.stderr.decode())
        calls = root / "hook-calls"
        box.hook_calls = calls.read_text().split() if calls.exists() else []
        path_file, modes_file = root / "runuser-path", root / "runuser-modes"
        box.runuser_path = path_file.read_text().strip() if path_file.exists() else None
        box.runuser_modes = [line.split(" ", 1) for line in modes_file.read_text().splitlines()] if modes_file.exists() else []
        yield box


def rejected(box, reason):
    assert box.result.returncode != 0, (reason, box.out, box.err)
    assert f"MIGRATION_OPERATOR_REJECTED reason={reason}" in box.err, (reason, box.err)
    assert "postgres://" not in box.out + box.err and "DATABASE_URL" not in box.out + box.err


# --- inspect: read-only, never takes a backup and never writes an approval ----------------------
with sandbox(operation="inspect", schema="ready", backup="absent") as box:
    assert box.result.returncode == 0, box.err
    assert json.loads(box.out) == {
        "candidate_sha": NEW, "bundle_sha256": box.digest, "run_id": int(RUN), "run_attempt": int(ATTEMPT),
        "artifact_id": int(ARTIFACT), "active_release_sha": OLD, "pending_migrations": [],
        "requires_migration": False, "backup_hook_ready": False, "d5_pending": False,
    }
with sandbox(operation="inspect") as box:
    report = json.loads(box.out)
    assert report["requires_migration"] is True and report["pending_migrations"] == PENDING
    assert report["backup_hook_ready"] is True
    assert box.hook_calls == [], "inspection must never run the backup hook"
    assert not box.approval.exists() and not box.audit.exists(), "inspection must not write an approval"
with sandbox(operation="inspect", lock="shared") as box:
    assert box.result.returncode == 0, "concurrent inspections must not block each other"
for options, reason in (
    (dict(lock="exclusive"), "deploy_lock_timeout"),
    (dict(verifier="reject"), "artifact_verification_failed"),
    (dict(verifier="binding"), "artifact_binding_mismatch"),
    (dict(d5_pending=True), "recovery_required"),
    (dict(schema="failed"), "schema_preflight_failed"),
    (dict(schema="inconsistent-pending"), "schema_preflight_invalid"),
    (dict(schema="inconsistent-ready"), "schema_preflight_invalid"),
    (dict(schema="bad-name"), "schema_preflight_invalid"),
    (dict(bundle=b"not a release bundle"), "invalid_bundle"),
    (dict(args=["inspect", "only-two-arguments"]), "invalid_arguments"),
    (dict(args=["inspect", NEW, "0" * 63, RUN, ATTEMPT, ARTIFACT]), "invalid_arguments"),
):
    with sandbox(operation="inspect", **options) as box:
        rejected(box, reason)
        assert box.hook_calls == [] and not box.approval.exists()

# --- the schema check runs as the runtime user, so that user must be able to reach the release ----
with sandbox(operation="inspect") as box:
    releases = str(box.root / "releases")
    assert box.runuser_path and box.runuser_path.startswith(releases + "/.migration-inspect."), (
        "the schema check must run from RELEASE_ROOT, not from the root-only state directory")
    *directories, script = box.runuser_modes
    assert directories and directories[-1][1] == releases, directories
    assert all(int(mode, 8) & 0o001 for mode, _ in directories), f"the runtime user cannot traverse {directories}"
    assert int(script[0], 8) & 0o004, f"the runtime user cannot read the schema check: {script}"

# --- authorize: the happy path records exactly one bound approval and one audit record ----------
with sandbox(repeat=True) as box:
    assert box.result.returncode == 0, box.err
    assert box.out.strip() == (
        f"MIGRATION_APPROVAL_RECORDED sha={NEW} run={RUN} attempt={ATTEMPT} artifact={ARTIFACT} "
        f"migrations={','.join(PENDING)} backup=B1"
    )
    assert box.approval.read_text() == f"expand-contract {OLD} sha256:{box.digest}\n"
    assert stat.S_IMODE(box.approval.stat().st_mode) == 0o600
    assert json.loads(box.audit.read_text()) == {
        "schema": 1, "candidate_sha": NEW, "active_release_sha": OLD, "bundle_sha256": box.digest,
        "release_run_id": int(RUN), "release_attempt": int(ATTEMPT), "artifact_id": int(ARTIFACT),
        "approval_workflow_run_id": int(APPROVAL_RUN), "workflow_actor": "release-bot",
        "pending_migrations": PENDING, "backup_receipt": "B1",
        "backup_log_sha256": hashlib.sha256(BACKUP_LINE.encode()).hexdigest(),
        "approval": f"expand-contract {OLD} sha256:{box.digest}",
    }
    assert stat.S_IMODE(box.audit.stat().st_mode) == 0o600
    assert box.hook_calls == [NEW], "a fresh backup is taken for exactly this candidate"
    assert not list((box.root / "config/approvals").glob(".migration-approval.*")), "no staging leftovers"
    assert not list((box.root / "state/staged").iterdir()), "the temporary bundle is always removed"
    assert [p.name for p in (box.root / "releases").iterdir()] == ["legacy"], "the extracted release is removed"
    # An approval is single use: a second authorization for the same commit is refused untouched.
    assert box.again.result.returncode != 0
    assert "MIGRATION_OPERATOR_REJECTED reason=approval_already_exists" in box.again.err
    assert box.approval.read_text() == f"expand-contract {OLD} sha256:{box.digest}\n"
    assert box.hook_calls == [NEW], "a refused retry must not take another backup"

# The text the helper writes is exactly what the deployment helper demands.
DEPLOY_SOURCE = (HERE / "deploy.sh").read_text()
assert 'expected_approval="expand-contract $old_sha sha256:$digest"' in DEPLOY_SOURCE
assert "approval_file=$config_dir/approvals/$sha" in DEPLOY_SOURCE

# --- authorize: every refusal writes nothing, and the cheap checks happen before any backup -----
BEFORE_ANY_BACKUP = {
    "approval_already_exists", "active_release_changed", "pending_migrations_changed",
    "no_pending_migrations", "invalid_expected_migrations", "backup_hook_unavailable",
    "artifact_verification_failed", "artifact_binding_mismatch", "recovery_required",
    "deploy_lock_timeout", "invalid_arguments", "invalid_bundle",
}
for options, reason in (
    (dict(approval_exists=True), "approval_already_exists"),
    (dict(audit_exists=True), "audit_record_already_exists"),
    (dict(active="c" * 40), "active_release_changed"),
    (dict(expected=PENDING[0]), "pending_migrations_changed"),
    (dict(expected="not a list"), "invalid_expected_migrations"),
    (dict(schema="ready"), "no_pending_migrations"),
    (dict(schema="failed"), "schema_preflight_failed"),
    (dict(backup="absent"), "backup_hook_unavailable"),
    (dict(backup="not-executable"), "backup_hook_unavailable"),
    (dict(backup="fail"), "backup_verification_failed"),
    (dict(backup="no-receipt"), "backup_receipt_missing"),
    (dict(receipts="missing"), "backup_receipt_unavailable"),
    (dict(receipts="offsite-missing"), "backup_receipt_unavailable"),
    (dict(receipts="insecure-mode"), "backup_receipt_unavailable"),
    (dict(receipts="local-release"), "local_backup_receipt_mismatch"),
    (dict(receipts="local-id"), "local_backup_receipt_mismatch"),
    (dict(receipts="offsite-release"), "offsite_backup_receipt_mismatch"),
    (dict(receipts="offsite-no-neon"), "offsite_backup_receipt_mismatch"),
    (dict(receipts="unprefixed-evidence"), "local_backup_receipt_mismatch"),
    (dict(verifier="reject"), "artifact_verification_failed"),
    (dict(verifier="binding"), "artifact_binding_mismatch"),
    (dict(d5_pending=True), "recovery_required"),
    (dict(lock="exclusive"), "deploy_lock_timeout"),
    (dict(actor="bad actor"), "invalid_arguments"),
    (dict(old="not-a-commit"), "invalid_arguments"),
    (dict(bundle=b"not a release bundle"), "invalid_bundle"),
):
    with sandbox(**options) as box:
        rejected(box, reason)
        if reason in BEFORE_ANY_BACKUP:
            assert box.hook_calls == [], f"{reason}: no backup may be taken for a refused request"
        assert box.approval.exists() is bool(options.get("approval_exists")), f"{reason}: no approval written"
        assert box.audit.exists() is bool(options.get("audit_exists")), f"{reason}: no audit record written"
        if options.get("approval_exists"):
            assert box.approval.read_text() == "existing approval\n", "an existing approval is never overwritten"
        assert not list((box.root / "state/staged").iterdir()), f"{reason}: temporary bundle removed"
        assert [p.name for p in (box.root / "releases").iterdir()] == ["legacy"], f"{reason}: extracted release removed"

# --- forced command: the inspect and approve identities are not interchangeable -----------------
WRAPPER = (HERE / "migration-operator-ssh-command.sh").read_text()
assert "/usr/bin/sudo" in WRAPPER


def wrapper(user, command):
    with tempfile.TemporaryDirectory(prefix="nasj-migration-ssh-test-") as scratch:
        root = Path(scratch)
        (root / "bin").mkdir()
        (root / "bin/id").write_text('#!/bin/sh\necho "$FAKE_USER"\n')
        (root / "bin/sudo").write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$SUDO_ARGS"\n')
        for name in ("id", "sudo"):
            (root / "bin" / name).chmod(0o755)
        script = root / "wrapper.sh"
        script.write_text(WRAPPER.replace("/usr/bin/sudo", str(root / "bin/sudo")))
        env = {**os.environ, "PATH": f"{root}/bin:" + os.environ["PATH"], "FAKE_USER": user,
               "SUDO_ARGS": str(root / "sudo-args"), "SSH_ORIGINAL_COMMAND": command}
        result = subprocess.run(["bash", str(script)], capture_output=True, text=True, env=env, check=False)
        args = (root / "sudo-args").read_text().split("\n")[:-1] if (root / "sudo-args").exists() else None
        return result, args


DIGEST = "c" * 64
INSPECT = f"inspect {NEW} {DIGEST} {RUN} {ATTEMPT} {ARTIFACT}"
AUTHORIZE = f"authorize {NEW} {DIGEST} {RUN} {ATTEMPT} {ARTIFACT} {OLD} {','.join(PENDING)} release-bot {APPROVAL_RUN}"
result, args = wrapper("nasj-migration-inspect", INSPECT)
assert result.returncode == 0 and args == ["-n", "/usr/local/sbin/nasj-migration-approval", "inspect",
                                            NEW, DIGEST, RUN, ATTEMPT, ARTIFACT], (result, args)
result, args = wrapper("nasj-migration-approve", AUTHORIZE)
assert result.returncode == 0 and args == [
    "-n", "/usr/local/sbin/nasj-migration-approval", "authorize", NEW, DIGEST, RUN, ATTEMPT, ARTIFACT, OLD,
    ",".join(PENDING), "release-bot", APPROVAL_RUN,
], (result, args)
for user, command in (
    ("nasj-migration-inspect", AUTHORIZE),
    ("nasj-migration-approve", INSPECT),
    ("nasj-deploy", INSPECT),
    ("nasj-deploy", AUTHORIZE),
    ("ubuntu", INSPECT),
    ("nasj-migration-inspect", INSPECT + " ; touch /tmp/pwned"),
    ("nasj-migration-inspect", INSPECT.upper()),
    ("nasj-migration-inspect", INSPECT.replace(NEW, "g" * 40)),
    ("nasj-migration-inspect", INSPECT + " extra"),
    ("nasj-migration-approve", AUTHORIZE.replace("release-bot", "bad;actor")),
    ("nasj-migration-approve", AUTHORIZE + " 1"),
    ("nasj-migration-inspect", ""),
    ("nasj-migration-approve", "bash -c id"),
):
    result, args = wrapper(user, command)
    assert result.returncode != 0 and args is None, (user, command, result, args)
print("Migration approval helper and forced-command regression checks passed")
