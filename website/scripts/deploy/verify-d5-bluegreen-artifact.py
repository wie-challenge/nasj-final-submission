#!/usr/bin/env python3
"""Verify a released D5 artifact and emit a short-lived receipt for the disposable controller."""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path


REPO = "wie-challenge/website"
WORKFLOW = f"{REPO}/.github/workflows/ci.yml"
MAX_SIZE = 1_073_741_824


def run(args: list[str]) -> str:
    result = subprocess.run(args, check=False, capture_output=True, text=True, timeout=300)
    if result.returncode:
        raise RuntimeError(f"verification command failed: {args[0]}")
    return result.stdout


def api(path: str) -> dict:
    return json.loads(run(["gh", "api", f"repos/{REPO}/{path}"]))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def extract_bundle(zip_path: Path, artifact_id: int, sha: str, bundle_path: Path) -> tuple[str, str, dict]:
    artifact = api(f"actions/artifacts/{artifact_id}")
    if artifact.get("expired") or artifact.get("name") not in ("production-release-1", "production-release-2", "production-release-3"):
        raise RuntimeError("artifact is not a retained production release")
    outer = sha256_file(zip_path)
    if artifact.get("digest") != f"sha256:{outer}":
        raise RuntimeError("outer artifact ZIP digest mismatch")
    with zipfile.ZipFile(zip_path) as archive:
        entries = archive.infolist()
        if sorted(entry.filename for entry in entries) != ["release.sha256", "release.tar.gz"]:
            raise RuntimeError("unexpected production artifact contents")
        if not (0 < archive.getinfo("release.tar.gz").file_size <= MAX_SIZE and archive.getinfo("release.sha256").file_size == 65):
            raise RuntimeError("production bundle exceeds the D5 size contract")
        expected = archive.read("release.sha256").decode("ascii").strip()
        actual = hashlib.sha256()
        with archive.open("release.tar.gz") as source, bundle_path.open("wb") as target:
            while block := source.read(1024 * 1024):
                target.write(block)
                actual.update(block)
        if expected != actual.hexdigest():
            raise RuntimeError("inner release bundle digest mismatch")
    import tarfile
    with tarfile.open(bundle_path, "r:gz") as tar:
        member = tar.getmember(".release.json")
        manifest = json.load(tar.extractfile(member))
    if manifest.get("sha") != sha:
        raise RuntimeError("release manifest source SHA mismatch")
    return expected, outer, artifact


def attestations(bundle: Path, sha: str) -> list[dict]:
    output = run([
        "gh", "attestation", "verify", str(bundle), "--repo", REPO,
        "--signer-workflow", WORKFLOW,
        "--source-ref", "refs/heads/main", "--source-digest", sha,
        "--deny-self-hosted-runners", "--format", "json",
    ])
    data = json.loads(output)
    return data if isinstance(data, list) else [data]


def invocations(records: list[dict]) -> list[tuple[int, int]]:
    result = set()
    pattern = re.compile(rf"^https://github\.com/{re.escape(REPO)}/actions/runs/([0-9]+)/attempts/([0-9]+)$")
    for record in records:
        invocation = record.get("verificationResult", {}).get("statement", {}).get("predicate", {}).get("runDetails", {}).get("metadata", {}).get("invocationId")
        match = pattern.fullmatch(invocation or "")
        if match:
            result.add((int(match.group(1)), int(match.group(2))))
    return sorted(result)


def verify_run(run_id: int, attempt: int, sha: str, artifact_id: int, artifact: dict) -> dict:
    run_info = api(f"actions/runs/{run_id}/attempts/{attempt}")
    if not (
        run_info.get("id") == run_id
        and run_info.get("run_attempt") == attempt
        and run_info.get("head_sha") == sha
        and run_info.get("head_branch") == "main"
        and run_info.get("event") == "push"
        and run_info.get("path") == ".github/workflows/ci.yml"
        and run_info.get("repository", {}).get("full_name") == REPO
        and run_info.get("head_repository", {}).get("full_name") == REPO
        and run_info.get("status") == "completed"
        and run_info.get("conclusion") == "success"
    ):
        raise RuntimeError("attestation workflow run does not match completed successful main CI")
    jobs = api(f"actions/runs/{run_id}/attempts/{attempt}/jobs").get("jobs", [])
    for required in ("required", "release"):
        matches = [job for job in jobs if job.get("name") == required]
        if len(matches) != 1 or matches[0].get("status") != "completed" or matches[0].get("conclusion") != "success":
            raise RuntimeError(f"required D5 producer job did not pass: {required}")
    run_artifacts = api(f"actions/runs/{run_id}/artifacts").get("artifacts", [])
    expected_name = f"production-release-{attempt}"
    matches = [item for item in run_artifacts if item.get("id") == artifact_id and item.get("name") == expected_name and not item.get("expired")]
    if len(matches) != 1 or matches[0].get("digest") != artifact.get("digest"):
        raise RuntimeError("artifact ID, name, digest, and signed workflow attempt do not match")
    return run_info


def main() -> int:
    if len(sys.argv) != 5:
        print("usage: verify-d5-bluegreen-artifact.py ARTIFACT_ZIP ARTIFACT_ID SOURCE_SHA RECEIPT_OUTPUT", file=sys.stderr)
        return 2
    zip_path, artifact_text, sha, out_text = sys.argv[1:]
    if not re.fullmatch(r"[0-9]+", artifact_text) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise SystemExit("invalid artifact ID or source SHA")
    artifact_id = int(artifact_text)
    output = Path(out_text)
    if output.exists() or output.is_symlink():
        raise SystemExit("receipt output must not already exist")
    with tempfile.TemporaryDirectory(prefix="nasj-d5-bluegreen-") as scratch:
        bundle = Path(scratch) / "release.tar.gz"
        digest, outer, artifact = extract_bundle(Path(zip_path), artifact_id, sha, bundle)
        records = attestations(bundle, sha)
        matches = []
        for run_id, attempt in invocations(records):
            try:
                run_info = verify_run(run_id, attempt, sha, artifact_id, artifact)
                matches.append((run_id, attempt, run_info))
            except RuntimeError:
                continue
        if len(matches) != 1:
            raise RuntimeError("attestation must bind to exactly one successful matching release attempt")
        run_id, attempt, run_info = matches[0]
        main_sha = run(["gh", "api", f"repos/{REPO}/git/ref/heads/main", "--jq", ".object.sha"]).strip()
        if main_sha != sha:
            raise RuntimeError("signed source commit is no longer the current main head")
        receipt = {
            "source_sha": sha,
            "artifact_sha256": digest,
            "outer_artifact_sha256": outer,
            "artifact_id": artifact_id,
            "authorized": True,
            "attestation_verified": True,
            "replay_protection": True,
            "main_head": main_sha,
            "source_ref": "refs/heads/main",
            "workflow": WORKFLOW,
            "workflow_run": run_id,
            "workflow_attempt": attempt,
            "run_status": run_info["status"],
            "run_conclusion": run_info["conclusion"],
            "run_event": run_info["event"],
            "run_branch": run_info["head_branch"],
            "verified_at_epoch": int(time.time()),
        }
    output.parent.mkdir(parents=True, exist_ok=True)
    fd = output.open("xb")
    try:
        fd.write((json.dumps(receipt, sort_keys=True) + "\n").encode())
    finally:
        fd.close()
    output.chmod(0o600)
    print(f"D5_BLUEGREEN_RECEIPT_VERIFIED sha={sha} run={run_id} attempt={attempt} artifact_id={artifact_id} digest=sha256:{digest}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        print(f"D5_VERIFICATION_FAILED: {error}", file=sys.stderr)
        raise SystemExit(1)
