#!/usr/bin/env python3
"""Exercise the exact runner shell steps without production credentials."""
import collections
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import textwrap
import zipfile

WORKFLOW = pathlib.Path(".github/workflows/ci.yml").read_text()
INFRA_WORKFLOW = pathlib.Path(".github/workflows/infrastructure-apply.yml").read_text()
MIGRATION_HELPER = pathlib.Path("scripts/deploy/migration-approval.sh").read_text()
MIGRATION_SSH = pathlib.Path("scripts/deploy/migration-operator-ssh-command.sh").read_text()
RELEASE = WORKFLOW.split("\n  release:\n", 1)[1].split("\n  migration-inspection:\n", 1)[0]
INSPECTION = WORKFLOW.split("\n  migration-inspection:\n", 1)[1].split("\n  migration-approval:\n", 1)[0]
APPROVAL = WORKFLOW.split("\n  migration-approval:\n", 1)[1].split("\n  deploy:\n", 1)[0]
DEPLOY = WORKFLOW.split("\n  deploy:\n", 1)[1]
PREFLIGHT = INFRA_WORKFLOW.split("\n  preflight:\n", 1)[1].split("\n  configure:\n", 1)[0]
CONFIGURE = INFRA_WORKFLOW.split("\n  configure:\n", 1)[1]
EXPECTED_GATE = (
    "${{ !cancelled() && vars.PRODUCTION_DEPLOY_ENABLED == 'true' && "
    "github.event_name == 'push' && github.ref == 'refs/heads/main' && "
    "needs.required.result == 'success' && needs.release.result == 'success' && "
    "(vars.MIGRATION_APPROVAL_FLOW_ENABLED != 'true' || "
    "(needs.migration-inspection.result == 'success' && "
    "(needs.migration-inspection.outputs.requires_migration != 'true' || "
    "needs.migration-approval.result == 'success'))) }}"
)


def step(name):
    block = DEPLOY.split(f"      - name: {name}\n", 1)[1].split("      - name:", 1)[0]
    return textwrap.dedent(block.split("        run: |\n", 1)[1])


def release_step(name):
    block = RELEASE.split(f"      - name: {name}\n", 1)[1].split("      - name:", 1)[0]
    return textwrap.dedent(block.split("        run: |\n", 1)[1])


def run(script, env, error=None):
    result = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
    if error:
        assert result.returncode != 0 and error in result.stderr + result.stdout, result
    else:
        assert result.returncode == 0, result
    return result


assert f"    if: {EXPECTED_GATE}\n" in DEPLOY
assert "    needs: [required, release, migration-inspection, migration-approval]\n" in DEPLOY
assert "environment: production-migration-inspection" in WORKFLOW
assert "environment: production-migration-approval" in WORKFLOW
assert "needs.migration-inspection.outputs.requires_migration == 'true'" in WORKFLOW
assert "MIGRATION_APPROVAL_SSH_KEY" in WORKFLOW
assert "MIGRATION_INSPECT_SSH_KEY" in WORKFLOW
assert "MIGRATION_AUTHORIZATION_REQUIRED" not in WORKFLOW
assert "    if: github.ref == 'refs/heads/main'\n" in INFRA_WORKFLOW
assert "INFRA_WORKFLOW_ENABLED must be true" in INFRA_WORKFLOW
assert "production-infrastructure secret INFRA_SSH_KEY is missing" in INFRA_WORKFLOW
assert "nasj-migration-inspect) allowed=inspect" in MIGRATION_SSH
assert "nasj-migration-approve) allowed=authorize" in MIGRATION_SSH
assert "/usr/bin/sudo -n /usr/local/sbin/nasj-migration-approval inspect" in MIGRATION_SSH
assert "/usr/bin/sudo -n /usr/local/sbin/nasj-migration-approval authorize" in MIGRATION_SSH
for gate in (
    '"$verifier" "$tmp/bundle.tar.gz" "$sha" "$digest"',
    'flock -w 900 9',
    '"$backup_hook" "$sha"',
    '/var/lib/nasj-backup/latest-offsite',
    'ln -- "$audit_temp" "$audit_dir/$sha.json"',
    'ln -- "$approval_temp" "$approval_file"',
):
    assert gate in MIGRATION_HELPER
assert 'nasj-deploy' not in MIGRATION_SSH
assert "    if: always()\n" in WORKFLOW.split("\n  required:\n")[1].split("\n  release:\n")[0]
assert "test \"$CHECKS\" = success && test \"$APPLICATION\" = success && test \"$INFRASTRUCTURE\" = success" in WORKFLOW
assert "    environment: production\n" in DEPLOY
assert "      group: nasj-production\n      cancel-in-progress: false\n" in DEPLOY
assert "    timeout-minutes: 30\n" in DEPLOY
assert "    permissions:\n      actions: read\n" in DEPLOY
assert "id-token:" not in DEPLOY and "attestations:" not in DEPLOY
assert DEPLOY.index("Validate production SSH configuration") < DEPLOY.index("Fetch and verify")
assert 'if: always()' in DEPLOY.split("Remove temporary SSH credentials", 1)[1]
ssh = step("Deploy immutable release over pinned SSH")
for option in ("BatchMode=yes", "IdentitiesOnly=yes", "StrictHostKeyChecking=yes",
               "GlobalKnownHostsFile=/dev/null", "deploy-attested "):
    assert option in ssh

with tempfile.TemporaryDirectory() as directory:
    tmp = pathlib.Path(directory)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", tmp / "fixture"], check=True)
    key = (tmp / "fixture").read_text()
    pin = "[test.invalid]:2222 " + (tmp / "fixture.pub").read_text()
    env = dict(os.environ, RUNNER_TEMP=directory, GITHUB_ENV=str(tmp / "env"),
               DEPLOY_SSH_KEY=key, DEPLOY_KNOWN_HOSTS=pin,
               DEPLOY_HOST="test.invalid", DEPLOY_USER="nasj-deploy", DEPLOY_PORT="2222")
    preflight = step("Validate production SSH configuration")
    cases = [
        ("DEPLOY_SSH_KEY", "", "DEPLOY_SSH_KEY is missing"),
        ("DEPLOY_KNOWN_HOSTS", "", "DEPLOY_KNOWN_HOSTS is missing"),
        ("DEPLOY_SSH_KEY", "invalid private key", "DEPLOY_SSH_KEY is not a valid"),
        ("DEPLOY_KNOWN_HOSTS", pin.replace("test.invalid", "other.invalid"), "DEPLOY_KNOWN_HOSTS has no valid pin"),
        ("DEPLOY_KNOWN_HOSTS", "[test.invalid]:2222 ssh-ed25519 invalid", "DEPLOY_KNOWN_HOSTS has no valid pin"),
        ("DEPLOY_HOST", "-invalid", "DEPLOY_HOST is missing or invalid"),
        ("DEPLOY_USER", "bad user", "DEPLOY_USER is missing or invalid"),
        ("DEPLOY_PORT", "65536", "DEPLOY_PORT is missing or invalid"),
        ("DEPLOY_PORT", "022", "DEPLOY_PORT is missing or invalid"),
        ("DEPLOY_PORT", "2223", "DEPLOY_KNOWN_HOSTS has no valid pin"),
    ]
    for name, value, error in cases:
        result = run(preflight, dict(env, **{name: value}), error)
        if name in ("DEPLOY_SSH_KEY", "DEPLOY_KNOWN_HOSTS") and value:
            assert value not in result.stderr + result.stdout
        assert not list(tmp.glob("nasj-ssh.*"))
    run(preflight, env)
    ssh_dir = pathlib.Path((tmp / "env").read_text().strip().split("=", 1)[1])
    assert (ssh_dir / "key").stat().st_mode & 0o777 == 0o600
    run(step("Remove temporary SSH credentials"), dict(env, NASJ_SSH_DIR=str(ssh_dir)))
    assert not ssh_dir.exists()
    run(preflight, dict(env, DEPLOY_PORT="22", DEPLOY_KNOWN_HOSTS=pin.replace("[test.invalid]:2222", "test.invalid")))

    payload = b"disposable release"
    digest = hashlib.sha256(payload).hexdigest()
    archive = tmp / "fixture.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("release.tar.gz", payload)
        z.writestr("release.sha256", digest + "\n")
    gh = tmp / "gh"
    gh.write_text('#!/bin/bash\ncat "$FIXTURE_ARCHIVE"\n')
    gh.chmod(0o700)
    fetch = step("Fetch and verify exact release ZIP and bundle")
    env.update(FIXTURE_ARCHIVE=str(archive), GITHUB_REPOSITORY="fixture/nasj",
               PATH=f"{tmp}:{env['PATH']}", ARTIFACT="1", BUNDLE_DIGEST=digest)
    zip_digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    run(fetch, dict(env, ZIP_DIGEST="0" * 64), "archive.zip: FAILED")
    shutil.rmtree(tmp / "release")
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("release.tar.gz", b"tampered")
        z.writestr("release.sha256", digest + "\n")
    run(fetch, dict(env, ZIP_DIGEST=hashlib.sha256(archive.read_bytes()).hexdigest()),
        "release.tar.gz: FAILED")
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("release.tar.gz", payload)
        z.writestr("release.sha256", digest + "\n")
    shutil.rmtree(tmp / "release")
    zip_digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    run(fetch, dict(env, ZIP_DIGEST=zip_digest))
    assert (tmp / "release" / "release.tar.gz").read_bytes() == payload

    run_id = 987654
    source_sha = "a" * 40
    artifact_zip_digest = "b" * 64
    bundle_digest = "c" * 64
    metadata = {
        "id": 55,
        "name": "production-release-2",
        "size_in_bytes": 123,
        "digest": "sha256:" + artifact_zip_digest,
        "expired": False,
        "workflow_run": {
            "id": run_id,
            "head_sha": source_sha,
            "head_branch": "main",
        },
    }
    metadata_file = tmp / "artifact-metadata.json"
    metadata_file.write_text(json.dumps(metadata))
    gh = tmp / "gh"
    gh.write_text(textwrap.dedent("""\
        #!/bin/bash
        set -euo pipefail
        count=0
        [[ ! -f "$GH_CALL_COUNT" ]] || count=$(cat "$GH_CALL_COUNT")
        count=$((count + 1))
        printf '%s' "$count" > "$GH_CALL_COUNT"
        if (( count == 1 )); then
          echo 'gh: Not Found (HTTP 404)' >&2
          exit 4
        fi
        cat "$FIXTURE_METADATA"
        """))
    gh.chmod(0o700)
    binding_env = dict(
        os.environ,
        PATH=f"{tmp}:{os.environ['PATH']}",
        RUNNER_TEMP=directory,
        GITHUB_REPOSITORY="fixture/nasj",
        GITHUB_SHA=source_sha,
        GITHUB_RUN_ID=str(run_id),
        GITHUB_RUN_ATTEMPT="2",
        ARTIFACT="55",
        ZIP_DIGEST=artifact_zip_digest,
        BUNDLE_DIGEST=bundle_digest,
        GH_CALL_COUNT=str(tmp / "gh-call-count"),
        FIXTURE_METADATA=str(metadata_file),
    )
    run(release_step("Build signed-binding predicate from immutable upload metadata"), binding_env)
    assert (tmp / "gh-call-count").read_text() == "2"
    assert '"artifact_id": 55' in (tmp / "nasj-artifact-binding.json").read_text()

# --- Gate semantics: skipped, failed and cancelled dependencies ---------------------------------
DEPLOY_IF = DEPLOY.split("    if: ", 1)[1].split("\n", 1)[0]
assert DEPLOY_IF == EXPECTED_GATE
assert "always()" not in DEPLOY_IF and DEPLOY_IF.startswith("${{ !cancelled() && ")
INSPECTION_IF = INSPECTION.split("    if: ", 1)[1].split("\n", 1)[0]
assert "vars.MIGRATION_APPROVAL_FLOW_ENABLED == 'true'" in INSPECTION_IF
assert "vars.PRODUCTION_DEPLOY_ENABLED == 'true'" in INSPECTION_IF


def gate_allows(expression, variables, needs, cancelled=False, event="push", ref="refs/heads/main"):
    """Evaluate the exact deploy `if` text. A status function such as !cancelled() turns off
    GitHub's implicit 'every needed job succeeded' rule, so each dependency is named in the text."""
    assert expression.startswith("${{ ") and expression.endswith(" }}")
    python = expression[4:-3]
    python = python.replace("!cancelled()", "(not cancelled)").replace("&&", " and ").replace("||", " or ")
    python = re.sub(r"vars\.([A-Z_]+)", r'variables["\1"]', python)
    python = re.sub(r"needs\.([a-z-]+)\.outputs\.([a-z_]+)", r'output("\1", "\2")', python)
    python = re.sub(r"needs\.([a-z-]+)\.result", r'result("\1")', python)
    python = python.replace("github.event_name", "event").replace("github.ref", "ref")
    scope = {
        "__builtins__": {},
        "cancelled": cancelled,
        "event": event,
        "ref": ref,
        "variables": collections.defaultdict(str, variables),
        "output": lambda job, name: needs[job].get("outputs", {}).get(name, ""),
        "result": lambda job: needs[job]["result"],
    }
    return bool(eval(python, scope))  # the repository's own workflow text, never external input


SUCCESS, FAILURE, SKIPPED, CANCELLED = "success", "failure", "skipped", "cancelled"


def needs_state(required=SUCCESS, release=SUCCESS, inspection=SUCCESS, requires="false", approval=SKIPPED):
    return {
        "required": {"result": required},
        "release": {"result": release},
        "migration-inspection": {"result": inspection, "outputs": {"requires_migration": requires}},
        "migration-approval": {"result": approval},
    }


FLOW = {"PRODUCTION_DEPLOY_ENABLED": "true", "MIGRATION_APPROVAL_FLOW_ENABLED": "true"}
LEGACY = {"PRODUCTION_DEPLOY_ENABLED": "true"}
for label, variables, needs, expected in [
    ("ordinary release deploys without any approval", FLOW, needs_state(), True),
    ("approved migration deploys", FLOW, needs_state(requires="true", approval=SUCCESS), True),
    ("migration without a recorded approval is blocked", FLOW, needs_state(requires="true"), False),
    ("failed approval is blocked", FLOW, needs_state(requires="true", approval=FAILURE), False),
    ("cancelled approval is blocked", FLOW, needs_state(requires="true", approval=CANCELLED), False),
    ("failed inspection fails closed", FLOW, needs_state(inspection=FAILURE, requires=""), False),
    ("skipped inspection fails closed once the flow is enabled", FLOW,
     needs_state(inspection=SKIPPED, requires=""), False),
    ("failed release is blocked", FLOW, needs_state(release=FAILURE, inspection=SKIPPED, requires=""), False),
    ("failed checks are blocked", FLOW,
     needs_state(required=FAILURE, release=SKIPPED, inspection=SKIPPED, requires=""), False),
    ("deploy flag off", {"MIGRATION_APPROVAL_FLOW_ENABLED": "true"}, needs_state(), False),
    ("rollout not enabled: an ordinary release still deploys", LEGACY,
     needs_state(inspection=SKIPPED, requires=""), True),
    ("rollout not enabled: a failed release is still blocked", LEGACY,
     needs_state(release=FAILURE, inspection=SKIPPED, requires=""), False),
]:
    assert gate_allows(DEPLOY_IF, variables, needs) is expected, label
assert not gate_allows(DEPLOY_IF, FLOW, needs_state(), cancelled=True), "a cancelled workflow must not deploy"
assert not gate_allows(DEPLOY_IF, LEGACY, needs_state(inspection=SKIPPED, requires=""), cancelled=True)
assert not gate_allows(DEPLOY_IF, FLOW, needs_state(), event="pull_request")
assert not gate_allows(DEPLOY_IF, FLOW, needs_state(), ref="refs/heads/feature")

# --- Identity separation: the deployment key never reaches a migration job -----------------------
for secret in ("MIGRATION_APPROVAL_SSH_KEY", "MIGRATION_APPROVAL_KNOWN_HOSTS"):
    assert secret not in INSPECTION, "the inspection job must never receive an approval credential"
for secret in ("MIGRATION_INSPECT_SSH_KEY", "MIGRATION_INSPECT_KNOWN_HOSTS"):
    assert secret not in APPROVAL, "the approval job must use only its own credential"
assert "DEPLOY_SSH_KEY" not in INSPECTION + APPROVAL and "DEPLOY_SSH_KEY" in DEPLOY
assert "nasj-deploy" not in INSPECTION + APPROVAL
assert "nasj-migration-inspect@" in INSPECTION and "nasj-migration-approve@" in APPROVAL


def job_step(block, name):
    body = block.split(f"      - name: {name}\n", 1)[1].split("      - name:", 1)[0]
    return textwrap.dedent(body.split("        run: |\n", 1)[1])


def inspection_result(**changes):
    result = {
        "candidate_sha": "a" * 40, "bundle_sha256": "c" * 64, "run_id": 987654, "run_attempt": 2,
        "artifact_id": 55, "active_release_sha": "b" * 40, "pending_migrations": [],
        "requires_migration": False, "backup_hook_ready": True, "d5_pending": False,
    }
    result.update(changes)
    return result


# --- Inspection step: validates the host report, and an ordinary release never needs the hook ----
with tempfile.TemporaryDirectory() as directory:
    tmp = pathlib.Path(directory)
    (tmp / "release").mkdir()
    (tmp / "release" / "release.tar.gz").write_bytes(b"fixture bundle")
    (tmp / "ssh-dir").mkdir()
    (tmp / "bin").mkdir()
    fake_ssh = tmp / "bin" / "ssh"
    fake_ssh.write_text('#!/bin/bash\ncat >/dev/null\ncat "$FIXTURE_RESULT"\n')
    fake_ssh.chmod(0o700)
    inspect_env = dict(
        os.environ, PATH=f"{tmp / 'bin'}:{os.environ['PATH']}", RUNNER_TEMP=directory,
        NASJ_MIGRATION_SSH_DIR=str(tmp / "ssh-dir"), HOST="test.invalid", PORT="22",
        SHA="a" * 40, DIGEST="c" * 64, RUN_ID="987654", ATTEMPT="2", ARTIFACT="55",
        FIXTURE_RESULT=str(tmp / "result.json"), GITHUB_OUTPUT=str(tmp / "output"),
        GITHUB_STEP_SUMMARY=str(tmp / "summary"),
    )
    inspect_script = job_step(INSPECTION, "Inspect active release, schema and backup gate")

    def inspect(result, ok):
        (tmp / "result.json").write_text(json.dumps(result))
        (tmp / "output").write_text("")
        completed = subprocess.run(["bash", "-c", inspect_script], env=inspect_env, capture_output=True, text=True)
        assert (completed.returncode == 0) is ok, (result, completed)
        return dict(line.split("=", 1) for line in (tmp / "output").read_text().splitlines())

    outputs = inspect(inspection_result(backup_hook_ready=False), True)
    assert outputs == {"active_release_sha": "b" * 40, "requires_migration": "false", "pending_migrations": ""}
    outputs = inspect(inspection_result(pending_migrations=["m1", "m2"], requires_migration=True), True)
    assert outputs["requires_migration"] == "true" and outputs["pending_migrations"] == "m1,m2"
    for rejected in (
        inspection_result(pending_migrations=["m1"], requires_migration=True, backup_hook_ready=False),
        inspection_result(bundle_sha256="d" * 64),
        inspection_result(candidate_sha="e" * 40),
        inspection_result(run_attempt=1),
        inspection_result(artifact_id=56),
        inspection_result(d5_pending=True),
        inspection_result(active_release_sha="not-a-commit"),
        inspection_result(pending_migrations="m1"),
    ):
        inspect(rejected, False)

# --- Infrastructure workflow: a missing opt-in fails loudly and never creates the Environment ----
assert "environment:" not in PREFLIGHT, "preflight must not name (and so auto-create) the Environment"
assert "    needs: preflight\n" in CONFIGURE and "    environment: production-infrastructure\n" in CONFIGURE
preflight_script = textwrap.dedent(PREFLIGHT.split("        run: |\n", 1)[1])
run(preflight_script, dict(os.environ, ENABLED=""), "INFRA_WORKFLOW_ENABLED must be true")
run(preflight_script, dict(os.environ, ENABLED="false"), "INFRA_WORKFLOW_ENABLED must be true")
run(preflight_script, dict(os.environ, ENABLED="true"))
secrets_script = textwrap.dedent(
    CONFIGURE.split("      - name: Require the protected Environment secrets\n", 1)[1]
    .split("        run: |\n", 1)[1].split("      - name:", 1)[0]
)
all_set = dict(os.environ, INFRA_KEY="k", INFRA_KNOWN_HOSTS="h", INFRA_EXTRA_VARS="v")
run(secrets_script, all_set)
for missing in ("INFRA_KEY", "INFRA_KNOWN_HOSTS", "INFRA_EXTRA_VARS"):
    run(secrets_script, dict(all_set, **{missing: ""}), "is missing")
print("Delivery workflow regression checks passed")
