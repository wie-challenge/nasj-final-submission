#!/usr/bin/env python3
"""Exercise real Ed25519 signatures and release/source/artifact binding checks."""

import base64
import json
import subprocess
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).with_name("synthetic_attestation.py")


def command(*args: str, ok: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(["python3", str(SCRIPT), *args], text=True, capture_output=True)
    assert (result.returncode == 0) == ok, (args, result.stdout, result.stderr)
    return result


with tempfile.TemporaryDirectory(prefix="nasj-crypto-fixture-test-") as tmp:
    root = Path(tmp)
    private = root / "synthetic-private.pem"
    public = root / "synthetic-public.pem"
    artifact = root / "release.tar.gz"
    claim = root / "attestation.json"
    wrong_claim = root / "wrong-attestation.json"
    artifact.write_bytes(b"synthetic D5 release payload\n")
    subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", str(private)], check=True)
    subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)], check=True)
    sha = "7" * 40
    command("sign", "--artifact", str(artifact), "--source-sha", sha,
            "--private-key", str(private), "--output", str(claim))
    common = ("verify", "--artifact", str(artifact), "--source-sha", sha,
              "--claim", str(claim), "--public-key", str(public))
    command(*common)
    print("valid_ed25519_attestation PASS")

    envelope = json.loads(claim.read_text())
    envelope["signature_b64"] = "A" * len(envelope["signature_b64"])
    wrong_claim.write_text(json.dumps(envelope, sort_keys=True, separators=(",", ":")) + "\n")
    command("verify", "--artifact", str(artifact), "--source-sha", sha,
            "--claim", str(wrong_claim), "--public-key", str(public), ok=False)
    print("invalid_signature REJECTED")

    command("verify", "--artifact", str(artifact), "--source-sha", sha,
            "--claim", str(claim), "--public-key", str(public), ok=True)
    original = artifact.read_bytes()
    artifact.write_bytes(original + b"changed")
    command("verify", "--artifact", str(artifact), "--source-sha", sha,
            "--claim", str(claim), "--public-key", str(public), ok=False)
    print("incorrect_artifact_digest REJECTED")
    artifact.write_bytes(original)
    command("sign", "--artifact", str(artifact), "--source-sha", "8" * 40,
            "--private-key", str(private), "--output", str(wrong_claim))
    command("verify", "--artifact", str(artifact), "--source-sha", sha,
            "--claim", str(wrong_claim), "--public-key", str(public), ok=False)
    print("mismatched_source_identity REJECTED")

    envelope = json.loads(claim.read_text())
    payload = json.loads(base64.b64decode(envelope["payload_b64"]))
    payload["release_identity"] = "8" * 40
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    unsigned = root / "modified-payload.json"
    signature = root / "modified-signature.bin"
    unsigned.write_bytes(encoded)
    subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(private),
                    "-in", str(unsigned), "-out", str(signature)], check=True)
    envelope["payload_b64"] = base64.b64encode(encoded).decode()
    envelope["signature_b64"] = base64.b64encode(signature.read_bytes()).decode()
    wrong_claim.write_text(json.dumps(envelope, sort_keys=True, separators=(",", ":")) + "\n")
    command("verify", "--artifact", str(artifact), "--source-sha", sha,
            "--claim", str(wrong_claim), "--public-key", str(public), ok=False)
    print("mismatched_release_identity REJECTED")

print("Replay protection is exercised by D5 claim creation and replay rejection in guest qualification.")
