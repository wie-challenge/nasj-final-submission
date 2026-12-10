#!/usr/bin/env python3
"""Qualification-only Ed25519 attestation fixture. Never install on production hosts."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path


REPOSITORY = "wie-challenge/website"
WORKFLOW = ".github/workflows/ci.yml"
PREDICATE = "https://github.com/wie-challenge/website/attestations/artifact-binding/v1"


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def run(args: list[str]) -> None:
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def sign(args: argparse.Namespace) -> int:
    artifact = Path(args.artifact)
    source_sha = args.source_sha
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    payload = {
        "schema": 1,
        "repository": REPOSITORY,
        "source_sha": source_sha,
        "source_ref": "refs/heads/main",
        "workflow": WORKFLOW,
        "run_id": 761204,
        "run_attempt": 1,
        "artifact_id": 93014,
        "artifact_name": "production-release-1",
        "artifact_sha256": digest,
        "artifact_size": artifact.stat().st_size,
        "release_identity": source_sha,
        "authorized": True,
        "runner": "github-hosted-synthetic-fixture",
    }
    message = canonical(payload)
    with tempfile.TemporaryDirectory(prefix="nasj-synthetic-attestation-") as tmp:
        message_path = Path(tmp) / "payload.json"
        signature_path = Path(tmp) / "signature.bin"
        message_path.write_bytes(message)
        run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", args.private_key,
             "-in", str(message_path), "-out", str(signature_path)])
        envelope = {
            "payload_b64": base64.b64encode(message).decode("ascii"),
            "signature_b64": base64.b64encode(signature_path.read_bytes()).decode("ascii"),
        }
    Path(args.output).write_bytes(canonical(envelope) + b"\n")
    return 0


def verify(args: argparse.Namespace) -> int:
    bundle = Path(args.artifact)
    envelope = json.loads(Path(args.claim).read_text(encoding="ascii"))
    message = base64.b64decode(envelope["payload_b64"], validate=True)
    signature = base64.b64decode(envelope["signature_b64"], validate=True)
    payload = json.loads(message)
    if canonical(payload) != message:
        raise ValueError("attestation payload is not canonical JSON")
    expected_digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
    checks = {
        "schema": payload.get("schema") == 1,
        "repository": payload.get("repository") == REPOSITORY,
        "source_ref": payload.get("source_ref") == "refs/heads/main",
        "workflow": payload.get("workflow") == WORKFLOW,
        "source_sha": payload.get("source_sha") == args.source_sha,
        "release_identity": payload.get("release_identity") == args.source_sha,
        "artifact_binding": payload.get("artifact_sha256") == expected_digest,
        "artifact_size": payload.get("artifact_size") == bundle.stat().st_size,
        "authorization": payload.get("authorized") is True,
        "artifact_identity": payload.get("artifact_name") == "production-release-1"
        and payload.get("artifact_id") == 93014,
        "workflow_run": payload.get("run_id") == 761204 and payload.get("run_attempt") == 1,
    }
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        raise ValueError("attestation binding rejected: " + ",".join(failed))
    with tempfile.TemporaryDirectory(prefix="nasj-synthetic-verify-") as tmp:
        message_path = Path(tmp) / "payload.json"
        signature_path = Path(tmp) / "signature.bin"
        message_path.write_bytes(message)
        signature_path.write_bytes(signature)
        run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", args.public_key,
             "-in", str(message_path), "-sigfile", str(signature_path)])
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    sign_parser = subs.add_parser("sign")
    sign_parser.add_argument("--artifact", required=True)
    sign_parser.add_argument("--source-sha", required=True)
    sign_parser.add_argument("--private-key", required=True)
    sign_parser.add_argument("--output", required=True)
    sign_parser.set_defaults(func=sign)
    verify_parser = subs.add_parser("verify")
    verify_parser.add_argument("--artifact", required=True)
    verify_parser.add_argument("--source-sha", required=True)
    verify_parser.add_argument("--claim", required=True)
    verify_parser.add_argument("--public-key", required=True)
    verify_parser.set_defaults(func=verify)
    args = parser.parse_args()
    try:
        return args.func(args)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, subprocess.CalledProcessError) as error:
        print(f"SYNTHETIC_ATTESTATION_REJECTED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
