import gzip
import hashlib
import io
import json
import os
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from nasj_ai.research import archive, kumo_import
from nasj_ai.research import kumo_package as pkg
from nasj_ai.research import kumo_store as store


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def wire(members: list[tuple[tarfile.TarInfo, bytes]], *, pax: bool = False) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for info, data in members:
            info.size = len(data)
            if pax and not info.pax_headers:
                info.pax_headers = {"mtime": "1.25"}
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def create_package(source: Path, mutation: str = "") -> pkg.Identity:
    source.mkdir()
    data: dict[str, bytes] = {}
    policy = {
        "production_approved": False,
        "public_redistribution_approved": False,
        "new_inference_executed": False,
    }

    def put(path: str, value: dict[str, Any]) -> str:
        data[path] = store.encode(value)
        return sha(data[path])

    data[pkg.CHECKPOINT] = b"opaque checkpoint fixture, deliberately not a pickle"
    checkpoint = sha(data[pkg.CHECKPOINT])
    data["scripts/example.py"] = b"raise RuntimeError('archived code executed')"
    protocol = put(pkg.M + "anomaly_evaluation_protocol_v1.json", {})
    experiment = put(pkg.M + "kumo_finetuning_experiment.json", {})
    put(
        pkg.M + "kumo_finetuning_report.json",
        {
            "best_epoch": 4,
            "experiment_sha256": experiment,
            "checkpoint_hashes": {"best_finetuned_model.pth": checkpoint},
        },
    )
    put(
        pkg.M + "kumo_checkpoint_qualification.json",
        {
            "selected_epoch": 4,
            "selected_checkpoint_sha256": checkpoint,
            "experiment_sha256": experiment,
        },
    )

    def blind(path: str) -> str:
        data[path + "blind_scores.csv"] = b"fixture"
        return sha(b"fixture")

    calibration_blind = blind(pkg.GROUPS["calibration"][1])
    thresholds = put(
        pkg.THRESHOLDS,
        {
            "protocol_sha256": protocol,
            "blind_scores_sha256": calibration_blind,
        },
    )
    report_hashes: dict[str, str] = {}
    maps = {}
    for group, (path, folder, count) in pkg.GROUPS.items():
        evidence = {}
        for number in range(count):
            name = f"fixture_{number}.csv"
            data[folder + name] = b"aggregate fixture"
            evidence[name] = sha(data[folder + name])
        if mutation == "evidence" and group == "external":
            evidence["fixture_0.csv"] = "0" * 64
        maps[group] = evidence
        report = {
            "evidence_sha256": evidence,
            "checkpoint_sha256": checkpoint,
            "thresholds_sha256": thresholds,
        }
        if group == "calibration":
            report.update(protocol_sha256=protocol, blind_scores_sha256=calibration_blind)
        if group == "internal":
            report.update(
                protocol_sha256=protocol,
                blind_scores_sha256=blind(folder),
                calibration_report_sha256=report_hashes["calibration"],
            )
        if group in {"external", "uncertainty"}:
            report["internal_evaluation_sha256"] = report_hashes["internal"]
        if group == "external":
            report["blind_scores_sha256"] = blind(pkg.EXTERNAL + "scoring/")
        report_hashes[group] = put(path, report)
    uncertainty_path = pkg.GROUPS["uncertainty"][0]
    uncertainty = json.loads(data[uncertainty_path])
    uncertainty["external_evaluation_sha256"] = report_hashes["external"]
    report_hashes["uncertainty"] = put(uncertainty_path, uncertainty)
    protected = {pkg.CHECKPOINT: checkpoint, pkg.THRESHOLDS: thresholds}
    if mutation == "protected":
        protected = {pkg.CHECKPOINT: checkpoint, "missing": thresholds}
    rows = [{"path": p, "size_bytes": len(b), "sha256": sha(b)} for p, b in data.items()]
    payload = sum(map(len, data.values()))
    index: dict[str, Any] = {
        **policy,
        "version": "1.0.0",
        "package_name": "nasj_kumo_research",
        "classification": "private_research_only",
        "file_count": len(rows),
        "total_file_bytes": payload,
        "files": rows,
        "canonical_evaluated_checkpoint": pkg.CHECKPOINT,
        "canonical_checkpoint_sha256": checkpoint,
        "frozen_thresholds": pkg.THRESHOLDS,
        "frozen_thresholds_sha256": thresholds,
    }
    if mutation == "schema":
        index.pop("files")
    if mutation == "collision":
        index["files"][0]["path"] = pkg.THRESHOLDS + "/nested"
    if mutation in {"checkpoint", "thresholds", "size"}:
        path = pkg.THRESHOLDS if mutation == "thresholds" else pkg.CHECKPOINT
        data[path] = data[path][:-1] + b"!" if mutation != "size" else b"size mismatch"
    if mutation == "missing":
        data.pop(pkg.CHECKPOINT)
    if mutation == "unexpected":
        data.pop(pkg.CHECKPOINT)
        data["other"] = b"unexpected"
    members = [(pkg.INDEX, store.encode(index)), ("README.md", b"fixture"), *data.items()]
    raw = gzip.compress(
        wire([(tarfile.TarInfo("nasj-kumo/" + p), b) for p, b in members], pax=True)
    )
    archive_hash = sha(raw)
    companion = f"{archive_hash}  {pkg.ARCHIVE}\n".encode()
    export = store.encode(
        {
            **policy,
            "version": "1.0.0",
            "archive_sha256": archive_hash,
            "archive_size_bytes": len(raw),
            "uncompressed_file_bytes": payload,
            "exported_files": len(rows),
            "verified_archive_members": len(rows),
            "checkpoint_sha256": checkpoint,
            "thresholds_sha256": thresholds,
            "protected_artifacts": protected,
            "benchmark_report_sha256": report_hashes["benchmark"],
            "ablation_analysis_sha256": report_hashes["ablation"],
            "uncertainty_report_sha256": report_hashes["uncertainty"],
        }
    )
    audit = store.encode(
        {
            **policy,
            "version": "1.0.0",
            "archive_sha256": archive_hash,
            "export_report_sha256": sha(export),
            "verified_indexed_files": len(rows),
            "total_archive_members": len(rows) + 2,
            "protected_artifacts_verified": len(protected),
            "protected_artifacts_not_bundled": [],
            "canonical_checkpoint_sha256": checkpoint,
            "frozen_thresholds_sha256": thresholds,
            "external_evidence_verified": list(maps["external"]),
            "external_evidence_unresolved": [],
            "verified_evidence_entries": {k: len(v) for k, v in maps.items() if k != "external"},
            "static_reproducibility_audit_complete": True,
            "audit_scope": "static_archive_and_evidence_lineage",
            "limitations": ["Synthetic fixture."],
            "original_training_replay_gate_passed": False,
            "bitwise_reproducibility_established": False,
            "end_to_end_computational_reproduction_performed": False,
            "clinical_validation_complete": False,
        }
    )
    sources = dict(
        zip(
            (pkg.ARCHIVE, pkg.COMPANION, pkg.EXPORT, pkg.AUDIT),
            (raw, companion, export, audit),
            strict=True,
        )
    )
    for name, content in sources.items():
        (source / name).write_bytes(content)
    return pkg.Identity(
        {name: sha(content) for name, content in sources.items()},
        checkpoint,
        thresholds,
        len(raw),
        payload,
        len(rows),
        len(members),
        len(protected),
    )


@pytest.fixture
def fixture_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path, pkg.Identity]:
    source = tmp_path / "source"
    monkeypatch.setattr(store, "revision", lambda: "1" * 40)
    monkeypatch.setattr(store, "MIN_FREE", 0)
    return source, tmp_path / "private", create_package(source)


@pytest.mark.parametrize("name", [pkg.ARCHIVE, pkg.COMPANION, pkg.EXPORT, pkg.AUDIT])
def test_source_hashes(tmp_path: Path, name: str) -> None:
    source = tmp_path / "source"
    identity = create_package(source)
    path = source / name
    path.write_bytes(b"!" + path.read_bytes()[1:])
    with pytest.raises(archive.Rejected, match="digest"):
        pkg.validate(source, identity)


@pytest.mark.parametrize(
    "mutation",
    [
        "checkpoint",
        "thresholds",
        "missing",
        "size",
        "protected",
        "evidence",
        "schema",
        "collision",
        "unexpected",
    ],
)
def test_archive_integrity(tmp_path: Path, mutation: str) -> None:
    source = tmp_path / "source"
    identity = create_package(source, mutation)
    with pytest.raises(archive.Rejected):
        pkg.validate(source, identity)


@pytest.mark.parametrize(
    "kind",
    [
        "pax-key",
        "pax-traversal",
        "absolute",
        "symlink",
        "hardlink",
        "sparse",
        "device",
        "fifo",
        "oversize",
        "limit",
        "tar",
        "trailing",
        "gzip",
        "gzip-trailing",
    ],
)
def test_archive_security(kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
    info = tarfile.TarInfo("nasj-kumo/file")
    info.pax_headers = {"mtime": "1"}
    if kind == "pax-key":
        info.pax_headers["GNU.sparse.map"] = "0,0"
    if kind == "pax-traversal":
        info.pax_headers["path"] = "nasj-kumo/../escape"
    if kind == "absolute":
        info.name = "/absolute"
    if kind == "oversize":
        info.pax_headers["path"] = "a" * 2000
    info.type = {
        "symlink": tarfile.SYMTYPE,
        "hardlink": tarfile.LNKTYPE,
        "sparse": tarfile.GNUTYPE_SPARSE,
        "device": tarfile.CHRTYPE,
        "fifo": tarfile.FIFOTYPE,
    }.get(kind, tarfile.REGTYPE)
    raw = wire([(info, b"body")])
    if kind == "limit":
        monkeypatch.setattr(archive, "STREAM_LIMIT", 512)
    if kind == "tar":
        raw = b"?" + raw[1:]
    if kind == "trailing":
        raw += b"BAD"
    compressed = gzip.compress(raw)
    if kind == "gzip":
        compressed = compressed[:-2]
    if kind == "gzip-trailing":
        compressed += b"\0"
    stream = archive.TarStream(io.BufferedReader(archive.SingleGzip(io.BytesIO(compressed))))
    with pytest.raises(archive.Rejected):
        for _, size in stream.members(1, 1):
            stream.member(size, None, False)


def test_duplicate_effective_members(tmp_path: Path) -> None:
    source = tmp_path / "source"
    identity = create_package(source, "unexpected")
    path = source / pkg.ARCHIVE
    raw = gzip.decompress(path.read_bytes())
    # Rewrite the otherwise unexpected member to duplicate README via PAX path.
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        members = []
        for info in tar:
            handle = tar.extractfile(info)
            assert handle is not None
            if info.name.endswith("/other"):
                info.pax_headers = {**info.pax_headers, "path": "nasj-kumo/README.md"}
            members.append((info, handle.read()))
    compressed = gzip.compress(wire(members))
    path.write_bytes(compressed)
    hashes = {**identity.hashes, pkg.ARCHIVE: sha(compressed)}
    identity = pkg.Identity(
        hashes,
        identity.checkpoint,
        identity.thresholds,
        len(compressed),
        identity.payload_bytes,
        identity.files,
        identity.pax,
        identity.protected,
    )
    with pytest.raises(archive.Rejected, match="Duplicate"):
        pkg.read_archive(path, identity, None)


def test_concurrent_import(
    fixture_package: tuple[Path, Path, pkg.Identity], monkeypatch: pytest.MonkeyPatch
) -> None:
    source, root, identity = fixture_package
    originals = {p.name: p.read_bytes() for p in source.iterdir()}

    # The importer treats archived scripts/weights as bytes and never invokes outbound clients.
    def forbidden(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("Unexpected execution, deserialization, or network use")

    monkeypatch.setattr("pickle.load", forbidden)
    monkeypatch.setattr("pickle.loads", forbidden)
    monkeypatch.setattr("socket.create_connection", forbidden)
    monkeypatch.setattr("subprocess.run", forbidden)
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(store.import_package, source, root, identity) for _ in range(2)]
        first, second = [future.result() for future in futures]
    assert {first["status"], second["status"]} == {"IMPORTED", "ALREADY_IMPORTED"}
    assert first["receipt_identity"] == second["receipt_identity"]
    assert first["receipt_sha256"] == second["receipt_sha256"]
    completed = [p for p in root.iterdir() if p.is_dir()]
    assert len(completed) == 1
    assert {p.name: p.read_bytes() for p in source.iterdir()} == originals
    assert {p.name for p in completed[0].iterdir()} == {"artifacts", "original", "receipt.json"}
    assert all(p.stat().st_mode & 0o077 == 0 for p in completed[0].rglob("*"))
    assert not list(completed[0].rglob("release.json"))


@pytest.mark.parametrize(
    "failure", ["extraction", "replacement", "space", "permissions", "symlink"]
)
def test_failed_import(
    fixture_package: tuple[Path, Path, pkg.Identity], monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    source, root, identity = fixture_package
    if failure == "extraction":

        def fail(*args: Any) -> None:
            raise OSError("write failure")

        monkeypatch.setattr(archive.TarStream, "member", fail)
    if failure == "replacement":
        copy = store.copy_original

        def replace(src: Path, dst: Path, ident: pkg.Identity) -> None:
            original = src / pkg.ARCHIVE
            changed = src / "changed"
            changed.write_bytes(b"!" + original.read_bytes()[1:])
            os.replace(changed, original)
            copy(src, dst, ident)

        monkeypatch.setattr(store, "copy_original", replace)
    if failure == "space":
        monkeypatch.setattr(store, "MIN_FREE", 1 << 60)
    if failure == "permissions":
        root.mkdir()
        root.chmod(0o755)
    if failure == "symlink":
        root.symlink_to(source, target_is_directory=True)
    with pytest.raises((archive.Rejected, OSError)):
        store.import_package(source, root, identity)
    assert not (root / identity.hashes[pkg.ARCHIVE]).exists()
    assert not list(root.glob(".staging-*"))


def test_recovery_and_corruption(fixture_package: tuple[Path, Path, pkg.Identity]) -> None:
    source, root, identity = fixture_package
    digest = identity.hashes[pkg.ARCHIVE]
    root.mkdir(mode=0o700)
    staging = root / f".staging-{digest}"
    staging.mkdir(mode=0o700)
    unrelated = staging / "unrelated"
    unrelated.touch()
    with pytest.raises(OSError):
        store.import_package(source, root, identity)
    assert unrelated.exists()
    unrelated.unlink()
    with archive.create_private(staging / "owner") as marker:
        marker.write(digest.encode())
    (staging / "partial").touch()
    result = store.import_package(source, root, identity)
    assert result["recovered_interrupted_import"] is True
    assert not staging.exists()
    package = root / digest
    receipt_path = package / store.RECEIPT
    original_receipt = receipt_path.read_bytes()
    receipt = json.loads(original_receipt)
    receipt["production_approved"] = True
    receipt_path.write_bytes(store.encode(receipt))
    with pytest.raises(archive.Rejected, match="Receipt"):
        store.verified_result(package, identity, "VERIFIED")
    receipt_path.write_bytes(original_receipt)
    (package / "artifacts" / pkg.CHECKPOINT).write_bytes(b"changed")
    with pytest.raises(archive.Rejected):
        store.import_package(source, root, identity)


def test_dry_run_creates_no_store(
    fixture_package: tuple[Path, Path, pkg.Identity], monkeypatch: pytest.MonkeyPatch
) -> None:
    source, root, identity = fixture_package
    monkeypatch.setattr(kumo_import, "validate", lambda path: pkg.validate(path, identity))
    assert (
        kumo_import.main(
            ["import", "--dry-run", "--source", str(source), "--storage", str(root), "--json"]
        )
        == 0
    )
    assert not root.exists()


def test_atomic_publication(
    fixture_package: tuple[Path, Path, pkg.Identity], monkeypatch: pytest.MonkeyPatch
) -> None:
    source, root, identity = fixture_package
    rename = Path.rename

    def observe(path: Path, target: Path) -> Path:
        assert not target.exists()
        assert store.verified_result(path, identity, "VERIFIED")["status"] == "VERIFIED"
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", observe)
    result = store.import_package(source, root, identity)
    assert Path(result["package"]).is_dir()
