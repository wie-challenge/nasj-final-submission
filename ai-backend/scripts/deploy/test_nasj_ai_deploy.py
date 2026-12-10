#!/usr/bin/env python3
"""Isolated sandbox qualification tests for AI-P6 independent AI deployment."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import pwd
import subprocess
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEW, OLD = "a" * 40, "b" * 40
TEST_KUMO_CHECKPOINT = b"test-only-pinned-kumo-checkpoint"
TEST_KUMO_DIGEST = hashlib.sha256(TEST_KUMO_CHECKPOINT).hexdigest()
TEST_KUMO_DIR = "models/artifacts/wellness/anomaly/kumo/pretrained/upstream_5724bc9d0459"


def make_archive(sha: str = NEW, protocol: str = "nasouj.chat.v1") -> tuple[bytes, str]:
    buf = io.BytesIO()
    manifest = {
        "sha": sha,
        "protocol": protocol,
        "python": "3.12",
        "kumo_checkpoint_sha256": TEST_KUMO_DIGEST,
    }
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in {
            ".release.json": json.dumps(manifest).encode(),
            "pyproject.toml": b'[project]\nname = "nasj-ai"\nversion = "0.1.0"\n',
            "dist/nasj_ai-0.1.0-py3-none-any.whl": b"wheel-bytes",
            f"{TEST_KUMO_DIR}/final_model.pth": TEST_KUMO_CHECKPOINT,
            f"{TEST_KUMO_DIR}/curriculum_medium.yaml": b"test: true\n",
        }.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    raw = buf.getvalue()
    return raw, hashlib.sha256(raw).hexdigest()


def run_case(
    *,
    failure: str = "",
    protocol: str = "nasouj.chat.v1",
    sha: str = NEW,
    expect_success: bool = False,
) -> None:
    raw, digest = make_archive(sha=sha, protocol=protocol)
    with tempfile.TemporaryDirectory(prefix="nasj-ai-deploy-test-") as td:
        root = Path(td)
        for d in ("bin", "config/releases", "releases/legacy", "state/history"):
            (root / d).mkdir(parents=True)
        (root / "current").symlink_to(root / "releases/legacy")
        (root / "state/current").write_text(f"{OLD} {'0' * 64}\n")
        user = pwd.getpwuid(os.getuid()).pw_name
        extra_conf = ""
        if failure == "low-disk":
            extra_conf = "MIN_AI_FREE_BYTES=999999999999999\n"
        else:
            extra_conf = "MIN_AI_FREE_BYTES=1024\n"
        sync_cmd = root / "bin/sync-deps"
        sync_cmd.write_text(
            "#!/bin/sh\n"
            'if [ "$FAILURE" = "deps" ]; then echo "DEPS_FAILED" >&2; exit 1; fi\n'
            'mkdir -p "$1/.venv/bin"\n'
            'printf "#!/bin/sh\\nexit 0\\n" > "$1/.venv/bin/python"\n'
            'chmod 0755 "$1/.venv/bin/python"\n'
        )
        sync_cmd.chmod(0o755)
        (root / "config/deploy.conf").write_text(
            f"AI_RELEASE_ROOT={root}/releases\n"
            f"AI_CURRENT_LINK={root}/current\n"
            f"AI_RUNTIME_ENV={root}/runtime.env\n"
            f"AI_RUNTIME_USER={user}\n"
            "AI_WORKER_UNIT=nasj-ai-worker.service\n"
            "AI_PYTHON_BIN=python3\n"
            f"AI_SYNC_DEPS_CMD={sync_cmd}\n" + extra_conf
        )
        (root / "config/deploy.conf").chmod(0o600)
        (root / "state").chmod(0o700)
        (root / "state/history").chmod(0o700)
        (root / "releases").chmod(0o755)

        scripts = {
            "chown": "#!/bin/sh\nexit 0\n",
            "systemctl": (
                "#!/bin/sh\n"
                'if [ "$FAILURE" = "worker-start" ] && [ "$1" = "restart" ] && '
                '[ "$(readlink "$LIVE")" = "$NEW_REL" ]; then exit 1; fi\n'
                "exit 0\n"
            ),
            "runuser": "#!/bin/sh\nexit 0\n",
        }
        for name, body in scripts.items():
            p = root / "bin" / name
            p.write_text(body)
            p.chmod(0o755)

        supplied_digest = "0" * 64 if failure == "bad-digest" else digest
        if failure != "unauthorized":
            auth = root / "config/releases" / sha
            auth.write_text(f"sha256:{supplied_digest}\n")
            auth.chmod(0o600)

        helper = root / "nasj-ai-deploy-test.sh"
        src = (HERE / "nasj-ai-deploy.sh").read_text()
        src = src.replace(
            "e7c2c06ac290d5ad42c8528caaefea3e6e0cb3d77227d2eca79f81ee427811a5",
            TEST_KUMO_DIGEST,
        )
        src = src.replace("export PATH=/usr/sbin:/usr/bin:/sbin:/bin", "")
        src = src.replace("== 0:600", f"== {os.getuid()}:600")
        src = src.replace("== 0:755", f"== {os.getuid()}:755")
        src = src.replace("== 0:0:700", f"== {os.getuid()}:{os.getgid()}:700")
        src = src.replace(
            "stat -c '%u' \"$authorization\") != 0",
            f"stat -c '%u' \"$authorization\") != {os.getuid()}",
        )
        helper.write_text(src)

        env = {
            **os.environ,
            "PATH": f"{root}/bin:" + os.environ["PATH"],
            "NASJ_AI_CONFIG_DIR": str(root / "config"),
            "NASJ_AI_STATE_DIR": str(root / "state"),
            "LIVE": str(root / "current"),
            "NEW_REL": str(root / "releases" / sha),
            "FAILURE": failure,
        }
        res = subprocess.run(
            ["bash", str(helper), sha, f"sha256:{supplied_digest}"],
            input=raw,
            capture_output=True,
            env=env,
            check=False,
        )
        out = res.stdout + res.stderr
        assert (res.returncode == 0) == expect_success, (
            f"{failure}: rc={res.returncode} {out.decode()}"
        )
        if expect_success:
            assert b"AI_DEPLOY_READY" in out
            assert (root / "current").resolve() == (root / "releases" / sha).resolve()
            # Repeated deployment returns AI_DEPLOY_ALREADY_CURRENT
            rep = subprocess.run(
                ["bash", str(helper), sha, f"sha256:{supplied_digest}"],
                input=raw,
                capture_output=True,
                env=env,
                check=False,
            )
            assert rep.returncode == 0 and b"AI_DEPLOY_ALREADY_CURRENT" in rep.stdout
        else:
            assert (root / "current").resolve() == (root / "releases/legacy").resolve()
            if failure == "unauthorized":
                assert b"AI_RELEASE_AUTHORIZATION_REQUIRED" in out
            elif failure == "bad-digest":
                assert b"AI_ARTIFACT_DIGEST_MISMATCH" in out
            elif failure == "low-disk":
                assert b"INSUFFICIENT_AI_DEPLOY_STORAGE" in out
            elif failure == "deps":
                assert b"DEPS_FAILED" in out
            elif failure == "worker-start":
                assert b"AI_ROLLBACK_READY" in out
            elif protocol != "nasouj.chat.v1":
                assert b"AI_INCOMPATIBLE_PROTOCOL" in out
    print(f"PASS ai-deploy case={failure or protocol}")


def run_attested_suite() -> None:
    raw, digest = make_archive(sha=NEW, protocol="nasouj.chat.v1")
    with tempfile.TemporaryDirectory(prefix="nasj-ai-attested-test-") as td:
        root = Path(td)
        for d in ("bin", "config/releases", "releases/legacy", "state/history"):
            (root / d).mkdir(parents=True)
        (root / "current").symlink_to(root / "releases/legacy")
        (root / "state/current").write_text(f"{OLD} {'0' * 64}\n")
        user = pwd.getpwuid(os.getuid()).pw_name
        sync_cmd = root / "bin/sync-deps"
        sync_cmd.write_text(
            "#!/bin/sh\n"
            'mkdir -p "$1/venv/bin"\n'
            'printf "#!/bin/sh\\nexit 0\\n" > "$1/venv/bin/python"\n'
            'chmod 0755 "$1/venv/bin/python"\n'
        )
        sync_cmd.chmod(0o755)
        (root / "config/deploy.conf").write_text(
            f"AI_RELEASE_ROOT={root}/releases\n"
            f"AI_CURRENT_LINK={root}/current\n"
            f"AI_RUNTIME_ENV={root}/runtime.env\n"
            f"AI_RUNTIME_USER={user}\n"
            "AI_WORKER_UNIT=nasj-ai-worker.service\n"
            "AI_PYTHON_BIN=python3\n"
            f"AI_SYNC_DEPS_CMD={sync_cmd}\n"
            "MIN_AI_FREE_BYTES=1024\n"
        )
        (root / "config/deploy.conf").chmod(0o600)
        (root / "state").chmod(0o700)
        (root / "state/history").chmod(0o700)
        (root / "releases").chmod(0o755)
        (root / "config/enable-attested").write_text("")
        (root / "config/enable-attested").chmod(0o600)

        priv = root / "priv.pem"
        pub = root / "config/release-signing.pub"
        subprocess.run(
            ["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(priv)], check=True
        )
        subprocess.run(
            ["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)], check=True
        )
        pub.chmod(0o644)

        for name, body in {
            "chown": "#!/bin/sh\nexit 0\n",
            "systemctl": "#!/bin/sh\nexit 0\n",
            "runuser": "#!/bin/sh\nexit 0\n",
        }.items():
            p = root / "bin" / name
            p.write_text(body)
            p.chmod(0o755)

        helper = root / "nasj-ai-deploy-test.sh"
        src = (HERE / "nasj-ai-deploy.sh").read_text()
        src = src.replace(
            "e7c2c06ac290d5ad42c8528caaefea3e6e0cb3d77227d2eca79f81ee427811a5",
            TEST_KUMO_DIGEST,
        )
        src = src.replace("export PATH=/usr/sbin:/usr/bin:/sbin:/bin", "")
        src = src.replace("== 0:600", f"== {os.getuid()}:600")
        src = src.replace("== 0:0:600", f"== {os.getuid()}:{os.getgid()}:600")
        src = src.replace("== 0:0", f"== {os.getuid()}:{os.getgid()}")
        src = src.replace("== 0:755", f"== {os.getuid()}:755")
        src = src.replace("== 0:0:700", f"== {os.getuid()}:{os.getgid()}:700")
        helper.write_text(src)

        def build_payload(
            assertion_overrides: dict[str, str] | None = None, tamper_sig: bool = False
        ) -> bytes:
            assertion = {
                "repository": "wie-challenge/ai-backend",
                "workflow": "AI backend checks",
                "ref": "refs/heads/main",
                "sha": NEW,
                "run_id": "12345",
                "run_attempt": "1",
                "artifact_id": "67890",
                "artifact_digest": "sha256:" + "1" * 64,
                "bundle_sha256": digest,
                "protocol": "nasouj.chat.v1",
            }
            if assertion_overrides:
                assertion.update(assertion_overrides)
            a_file = root / "a.json"
            s_file = root / "a.sig"
            a_file.write_bytes(
                json.dumps(assertion, separators=(",", ":"), sort_keys=True).encode()
            )
            subprocess.run(
                [
                    "openssl",
                    "pkeyutl",
                    "-sign",
                    "-inkey",
                    str(priv),
                    "-rawin",
                    "-in",
                    str(a_file),
                    "-out",
                    str(s_file),
                ],
                check=True,
            )
            sig_bytes = s_file.read_bytes()
            if tamper_sig:
                sig_bytes = b"\x00" * len(sig_bytes)
            header = (
                base64.b64encode(a_file.read_bytes()) + b"\n" + base64.b64encode(sig_bytes) + b"\n"
            )
            return header + raw

        env = {
            **os.environ,
            "PATH": f"{root}/bin:" + os.environ["PATH"],
            "NASJ_AI_CONFIG_DIR": str(root / "config"),
            "NASJ_AI_STATE_DIR": str(root / "state"),
        }

        # 1. Invalid signature rejected
        r_bad_sig = subprocess.run(
            ["bash", str(helper), NEW, f"sha256:{digest}", "--attested"],
            input=build_payload(tamper_sig=True),
            capture_output=True,
            env=env,
            check=False,
        )
        assert r_bad_sig.returncode != 0 and b"AI_SIGNATURE_INVALID" in r_bad_sig.stderr

        # 2. Wrong repository rejected
        r_bad_repo = subprocess.run(
            ["bash", str(helper), NEW, f"sha256:{digest}", "--attested"],
            input=build_payload({"repository": "evil/repo"}),
            capture_output=True,
            env=env,
            check=False,
        )
        assert r_bad_repo.returncode != 0

        # 3. Valid attested deploy succeeds
        r_ok = subprocess.run(
            ["bash", str(helper), NEW, f"sha256:{digest}", "--attested"],
            input=build_payload(),
            capture_output=True,
            env=env,
            check=False,
        )
        assert r_ok.returncode == 0 and b"AI_DEPLOY_READY" in r_ok.stdout, r_ok.stderr.decode()

        # 4. Replay after rollback/pointer change is rejected
        (root / "current").unlink()
        (root / "current").symlink_to(root / "releases/legacy")
        r_replay = subprocess.run(
            ["bash", str(helper), NEW, f"sha256:{digest}", "--attested"],
            input=build_payload(),
            capture_output=True,
            env=env,
            check=False,
        )
        assert r_replay.returncode != 0 and b"AI_PROVENANCE_REPLAY_REJECTED" in r_replay.stderr

        # 5. Interrupted pending file blocks new deploys
        (root / "state/pending").write_text("interrupted\n")
        r_pending = subprocess.run(
            ["bash", str(helper), NEW, f"sha256:{digest}", "--attested"],
            input=build_payload(),
            capture_output=True,
            env=env,
            check=False,
        )
        assert r_pending.returncode != 0 and b"AI_RECOVERY_REQUIRED" in r_pending.stderr
    print("PASS ai-deploy --attested suite")


if __name__ == "__main__":
    run_case(expect_success=True)
    run_case(failure="unauthorized")
    run_case(failure="bad-digest")
    run_case(protocol="nasouj.legacy.v0")
    run_case(failure="deps")
    run_case(failure="worker-start")
    run_case(failure="low-disk")
    run_attested_suite()
    for bad_cmd in (
        "",
        "bash",
        f"deploy-ai {NEW} sha256:{'c' * 64}; id",
        f"deploy {NEW} sha256:{'c' * 64}",
    ):
        r = subprocess.run(
            ["bash", str(HERE / "nasj-ai-ssh-command.sh")],
            env={**os.environ, "SSH_ORIGINAL_COMMAND": bad_cmd},
            capture_output=True,
            check=False,
        )
        assert r.returncode != 0
    print("PASS ai-ssh-command rejection")
