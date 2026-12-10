#!/usr/bin/env python3
"""Qualification-only gh API/attestation response shim for one disposable guest."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
from pathlib import Path

VERIFY = Path("/usr/local/libexec/nasj-qualification-synthetic-attestation.py")
CLAIM = Path("/etc/nasj/qualification-attestation.json")
PUBKEY = Path("/etc/nasj/qualification-attestation.pub")
REPOSITORY = "wie-challenge/website"
WORKFLOW = ".github/workflows/ci.yml"
INVOCATION = f"https://github.com/{REPOSITORY}/actions/runs/761204/attempts/1"


def signed_payload() -> dict:
    envelope = json.loads(CLAIM.read_text(encoding="ascii"))
    return json.loads(base64.b64decode(envelope["payload_b64"], validate=True))


def record(predicate_type: str, predicate: dict) -> dict:
    return {"verificationResult": {
        "signature": {"certificate": {"runInvocationURI": INVOCATION}},
        "statement": {"predicateType": predicate_type, "predicate": predicate},
    }}


def main(argv: list[str]) -> int:
    if not argv:
        return 2
    payload = signed_payload()
    if argv[0] == "attestation" and len(argv) >= 3 and argv[1] == "verify":
        bundle = Path(argv[2])
        options = dict(zip(argv[3::2], argv[4::2]))
        required = {
            "--repo": REPOSITORY,
            "--signer-workflow": f"{REPOSITORY}/{WORKFLOW}",
            "--source-ref": "refs/heads/main",
            "--source-digest": payload["source_sha"],
        }
        for key, value in required.items():
            if options.get(key) != value:
                return 1
        if "--deny-self-hosted-runners" not in argv:
            return 1
        subprocess.run(["python3", str(VERIFY), "verify", "--artifact", str(bundle),
                        "--source-sha", payload["source_sha"], "--claim", str(CLAIM),
                        "--public-key", str(PUBKEY)], check=True)
        slsa = {"runDetails": {"metadata": {"invocationId": INVOCATION}}}
        binding = {
            "schema": payload["schema"],
            "repository": payload["repository"],
            "source_sha": payload["source_sha"],
            "source_ref": payload["source_ref"],
            "workflow": payload["workflow"],
            "run_id": payload["run_id"],
            "run_attempt": payload["run_attempt"],
            "artifact_id": payload["artifact_id"],
            "artifact_name": payload["artifact_name"],
            "zip_digest": "sha256:" + payload["artifact_sha256"],
            "bundle_sha256": payload["artifact_sha256"],
            "size_in_bytes": payload["artifact_size"],
        }
        if "--predicate-type" in argv:
            i = argv.index("--predicate-type")
            if argv[i + 1] != "https://github.com/wie-challenge/website/attestations/artifact-binding/v1":
                return 1
            print(json.dumps([record(argv[i + 1], binding)]))
        else:
            print(json.dumps([record("https://slsa.dev/provenance/v1", slsa)]))
        return 0
    if argv[0] == "api" and len(argv) >= 2:
        path = argv[1]
        if path == f"repos/{REPOSITORY}/git/ref/heads/main":
            print(payload["source_sha"])
        elif path == f"repos/{REPOSITORY}/actions/artifacts/{payload['artifact_id']}":
            print(json.dumps({
                "id": payload["artifact_id"], "name": payload["artifact_name"],
                "digest": "sha256:" + payload["artifact_sha256"],
                "size_in_bytes": payload["artifact_size"], "expired": False,
                "workflow_run": {"id": payload["run_id"], "head_sha": payload["source_sha"],
                                 "head_branch": "main"},
            }))
        elif path == f"repos/{REPOSITORY}/actions/runs/{payload['run_id']}/attempts/{payload['run_attempt']}":
            print(json.dumps({
                "id": payload["run_id"], "run_attempt": payload["run_attempt"],
                "head_sha": payload["source_sha"], "head_branch": "main", "event": "push",
                "path": WORKFLOW, "status": "completed", "conclusion": "success",
                "repository": {"full_name": REPOSITORY}, "head_repository": {"full_name": REPOSITORY},
            }))
        elif path == f"repos/{REPOSITORY}/actions/runs/{payload['run_id']}/attempts/{payload['run_attempt']}/jobs":
            jobs = [{"name": name, "run_id": payload["run_id"], "run_attempt": payload["run_attempt"],
                     "status": "completed", "conclusion": "success"} for name in ("required", "release")]
            print(json.dumps({"jobs": jobs}))
        else:
            return 1
        return 0
    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (OSError, KeyError, ValueError, json.JSONDecodeError, subprocess.CalledProcessError) as error:
        print(f"SYNTHETIC_GH_REJECTED: {error}", file=sys.stderr)
        raise SystemExit(1)
