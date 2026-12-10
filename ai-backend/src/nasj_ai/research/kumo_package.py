"""Trusted identities and lineage checks for NASJ Kumo research package v1."""

import hashlib
import io
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .archive import JSON_LIMIT, Rejected, SingleGzip, TarStream, parse_json, require, safe_path

ARCHIVE = "nasj_kumo_research_v1.tar.gz"
COMPANION = "nasj_kumo_research_v1.sha256"
EXPORT = "kumo_research_export_v1.json"
AUDIT = "kumo_final_reproducibility_audit_v1.json"
CHECKPOINT = "models/finetuned/nasj_kumo_physiological_v1/best_finetuned_model.pth"
THRESHOLDS = "evaluation/anomaly_calibration_v1/scoring/thresholds.json"
INDEX = "PACKAGE_INDEX.json"
METADATA = {INDEX, "README.md"}
M = "manifests/"
V = "evaluation/"
EXTERNAL = V + "physionet_external_evaluation_v1/"
GROUPS = {
    "calibration": (
        M + "anomaly_calibration_report_v1.json",
        V + "anomaly_calibration_v1/scoring/",
        7,
    ),
    "internal": (
        M + "anomaly_independent_evaluation_report_v1.json",
        V + "anomaly_independent_test_v1/scoring/",
        13,
    ),
    "ablation": (M + "kumo_motion_ablation_analysis_v1.json", V + "kumo_motion_ablation_v1/", 5),
    "benchmark": (M + "kumo_resource_benchmark_v1.json", V + "kumo_resource_benchmark_v1/", 10),
    "uncertainty": (EXTERNAL + "uncertainty/uncertainty_report.json", EXTERNAL + "uncertainty/", 5),
    "external": (M + "physionet_external_evaluation_report_v1.json", EXTERNAL + "analysis/", 18),
}
DOCS = {report for report, _, _ in GROUPS.values()} | {
    INDEX,
    THRESHOLDS,
    M + "kumo_finetuning_report.json",
    M + "kumo_checkpoint_qualification.json",
}
POLICY = {
    "research_only": True,
    "production_approved": False,
    "public_redistribution_approved": False,
    "clinical_validation_complete": False,
    "original_training_replay_passed": False,
    "bitwise_reproducibility_established": False,
    "full_computational_reproduction_performed": False,
    "runtime_qualification_complete": False,
}


@dataclass(frozen=True)
class Identity:
    hashes: dict[str, str]
    checkpoint: str
    thresholds: str
    archive_bytes: int = 474994879
    payload_bytes: int = 529574419
    files: int = 293
    pax: int = 293
    protected: int = 195


FROZEN = Identity(
    {
        ARCHIVE: "3a48d4936b500012996b38bfd71fcb72ab600f73811df548248a187313a435ea",
        COMPANION: "6aaf26afd039cd9ee71046a2f28a655380d4507bb251cf9cca2ad66b1bd90b51",
        EXPORT: "33b901ea57f16e7278e10c2c66c2ae2ab3217569fa2f4176b173f61a62e2daa2",
        AUDIT: "5a8adcf20941d4a0714dd5743ba5061dee0d03c1c0cabb7687702d1a546f1be6",
    },
    "bc34ee8b858bdd87f00e638c302c68dda09068610486c6817d2d80a009680002",
    "f6bb423c44c8de7c2d43d91c93976e6db826c4d760ec9a61e265f9e0e641d7dc",
)


def open_regular(path: Path) -> io.BufferedReader:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode), "Expected a regular file", "SECURITY_REJECTION")
        return io.BufferedReader(io.FileIO(fd, "rb"))
    except BaseException:
        os.close(fd)
        raise


def source_limit(name: str, identity: Identity) -> int:
    return identity.archive_bytes if name == ARCHIVE else JSON_LIMIT


def read_manifest(path: Path, digest: str) -> bytes:
    with open_regular(path) as handle:
        data = handle.read(JSON_LIMIT + 1)
    require(
        len(data) <= JSON_LIMIT and hashlib.sha256(data).hexdigest() == digest,
        f"Source digest or size mismatch: {path.name}",
    )
    return data


def inventory(index: dict[str, Any], identity: Identity) -> dict[str, tuple[int, str]]:
    rows = index["files"]
    require(
        isinstance(rows, list) and len(rows) == index["file_count"] == identity.files,
        "Invalid package index count",
    )
    items: dict[str, tuple[int, str]] = {}
    for row in rows:
        require(
            isinstance(row, dict) and set(row) == {"path", "size_bytes", "sha256"},
            "Invalid package index row",
        )
        path = safe_path(row["path"])
        size, digest = row["size_bytes"], row["sha256"]
        require(
            path not in items and path not in METADATA,
            "Duplicate or reserved index path",
            "SECURITY_REJECTION",
        )
        require(
            type(size) is int and size >= 0 and re.fullmatch("[a-f0-9]{64}", digest),
            "Invalid package index size or hash",
        )
        items[path] = size, digest
    paths = items.keys() | METADATA
    require(
        not any(str(parent) in paths for p in paths for parent in Path(p).parents),
        "File and directory path collision",
        "SECURITY_REJECTION",
    )
    require(
        sum(size for size, _ in items.values())
        == index["total_file_bytes"]
        == identity.payload_bytes,
        "Indexed payload size mismatch",
    )
    return items


def read_archive(
    source: Path, identity: Identity, target: Path | None
) -> tuple[dict[str, tuple[int, str]], dict[str, dict[str, Any]]]:
    observed: dict[str, tuple[int, str]] = {}
    docs: dict[str, dict[str, Any]] = {}
    expected: dict[str, tuple[int, str]] = {}
    with open_regular(source) as handle:
        require(
            os.fstat(handle.fileno()).st_size == identity.archive_bytes, "Archive size mismatch"
        )
        require(
            hashlib.file_digest(handle, "sha256").hexdigest() == identity.hashes[ARCHIVE],
            "Archive digest mismatch",
        )
        handle.seek(0)
        with io.BufferedReader(SingleGzip(handle)) as zipped:
            stream = TarStream(zipped)
            for path, size in stream.members(identity.files + 2, identity.pax):
                require(
                    path not in observed, "Duplicate effective archive path", "SECURITY_REJECTION"
                )
                require(bool(observed) or path == INDEX, "Package index must be first")
                require(path in METADATA or path in expected, "Unexpected archive member")
                if path in expected:
                    require(size == expected[path][0], "Indexed member size mismatch")
                if path in DOCS:
                    require(size <= JSON_LIMIT, "Oversized manifest", "SECURITY_REJECTION")
                digest, data = stream.member(size, target / path if target else None, path in DOCS)
                observed[path] = size, digest
                if path in expected:
                    require(observed[path] == expected[path], f"Indexed digest mismatch: {path}")
                if path in DOCS:
                    docs[path] = parse_json(data)
                if path == INDEX:
                    expected = inventory(docs[path], identity)
    require(observed.keys() == expected.keys() | METADATA, "Incomplete archive inventory")
    return observed, docs


def lineage(
    identity: Identity,
    observed: dict[str, tuple[int, str]],
    docs: dict[str, dict[str, Any]],
    export: dict[str, Any],
    audit: dict[str, Any],
) -> dict[str, Any]:
    index = docs[INDEX]
    archive_digest = identity.hashes[ARCHIVE]

    def link(path: str, digest: str) -> None:
        require(path in observed and observed[path][1] == digest, f"Broken lineage: {path}")

    require(
        index["version"] == export["version"] == audit["version"] == "1.0.0"
        and index["package_name"] == "nasj_kumo_research"
        and index["classification"] == "private_research_only",
        "Invalid package classification",
    )
    require(
        export["archive_sha256"] == audit["archive_sha256"] == archive_digest
        and audit["export_report_sha256"] == identity.hashes[EXPORT]
        and export["archive_size_bytes"] == identity.archive_bytes
        and export["uncompressed_file_bytes"] == identity.payload_bytes,
        "Export and audit identities disagree",
    )
    require(
        export["exported_files"]
        == export["verified_archive_members"]
        == audit["verified_indexed_files"]
        == identity.files
        and audit["total_archive_members"] == len(observed),
        "Export and audit counts disagree",
    )
    require(
        all(
            record[key] is False
            for record in (index, export, audit)
            for key in (
                "production_approved",
                "public_redistribution_approved",
                "new_inference_executed",
            )
        ),
        "Research policy mismatch",
    )
    for key in (
        "original_training_replay_gate_passed",
        "bitwise_reproducibility_established",
        "end_to_end_computational_reproduction_performed",
        "clinical_validation_complete",
    ):
        require(audit[key] is False, "Unexpected research approval or qualification")
    require(
        audit["static_reproducibility_audit_complete"] is True
        and audit["audit_scope"] == "static_archive_and_evidence_lineage",
        "Invalid audit scope",
    )
    protected = export["protected_artifacts"]
    require(
        isinstance(protected, dict)
        and len(protected) == audit["protected_artifacts_verified"] == identity.protected
        and audit["protected_artifacts_not_bundled"] == [],
        "Protected inventory mismatch",
    )
    for path, digest in protected.items():
        link(path, digest)
    link(CHECKPOINT, identity.checkpoint)
    link(THRESHOLDS, identity.thresholds)
    require(
        index["canonical_evaluated_checkpoint"] == CHECKPOINT
        and index["frozen_thresholds"] == THRESHOLDS
        and index["canonical_checkpoint_sha256"]
        == export["checkpoint_sha256"]
        == audit["canonical_checkpoint_sha256"]
        == identity.checkpoint
        and index["frozen_thresholds_sha256"]
        == export["thresholds_sha256"]
        == audit["frozen_thresholds_sha256"]
        == identity.thresholds,
        "Frozen identity mismatch",
    )
    counts = {}
    for group, (report, folder, count) in GROUPS.items():
        doc = docs[report]
        entries = doc["evidence_sha256"]
        require(
            isinstance(entries, dict) and len(entries) == count, f"Invalid evidence count: {group}"
        )
        for name, digest in entries.items():
            require("/" not in safe_path(name), "Evidence basename required")
            link(folder + name, digest)
        counts[group] = count
        if group != "ablation":
            require(
                doc["checkpoint_sha256"] == identity.checkpoint
                and doc["thresholds_sha256"] == identity.thresholds,
                f"Model lineage mismatch: {group}",
            )
        if group == "external":
            require(
                sorted(entries) == sorted(audit["external_evidence_verified"])
                and audit["external_evidence_unresolved"] == [],
                "External evidence mismatch",
            )
    require(
        audit["verified_evidence_entries"] == {k: v for k, v in counts.items() if k != "external"},
        "Primary audit evidence count mismatch",
    )
    for group, name in (
        ("benchmark", "benchmark_report"),
        ("ablation", "ablation_analysis"),
        ("uncertainty", "uncertainty_report"),
    ):
        link(GROUPS[group][0], export[name + "_sha256"])
    calibration, internal, external = (
        docs[GROUPS[k][0]] for k in ("calibration", "internal", "external")
    )
    uncertainty = docs[GROUPS["uncertainty"][0]]
    link(GROUPS["internal"][0], external["internal_evaluation_sha256"])
    link(GROUPS["internal"][0], uncertainty["internal_evaluation_sha256"])
    link(GROUPS["external"][0], uncertainty["external_evaluation_sha256"])
    link(GROUPS["calibration"][0], internal["calibration_report_sha256"])
    for doc in (calibration, internal, docs[THRESHOLDS]):
        link(M + "anomaly_evaluation_protocol_v1.json", doc["protocol_sha256"])
    for doc, folder in (
        (calibration, GROUPS["calibration"][1]),
        (internal, GROUPS["internal"][1]),
        (external, EXTERNAL + "scoring/"),
        (docs[THRESHOLDS], GROUPS["calibration"][1]),
    ):
        link(folder + "blind_scores.csv", doc["blind_scores_sha256"])
    fine = docs[M + "kumo_finetuning_report.json"]
    qualified = docs[M + "kumo_checkpoint_qualification.json"]
    link(M + "kumo_finetuning_experiment.json", fine["experiment_sha256"])
    require(
        fine["best_epoch"] == qualified["selected_epoch"] == 4
        and fine["checkpoint_hashes"]["best_finetuned_model.pth"] == identity.checkpoint
        and qualified["selected_checkpoint_sha256"] == identity.checkpoint
        and qualified["experiment_sha256"] == fine["experiment_sha256"],
        "Checkpoint selection mismatch",
    )
    limitations = audit["limitations"]
    require(
        isinstance(limitations, list)
        and limitations
        and all(isinstance(x, str) for x in limitations),
        "Invalid audit limitations",
    )
    return {
        "package_version": index["version"],
        "package_identity": archive_digest,
        "archive_sha256": archive_digest,
        "checksum_companion_sha256": identity.hashes[COMPANION],
        "export_report_sha256": identity.hashes[EXPORT],
        "audit_report_sha256": identity.hashes[AUDIT],
        "canonical_checkpoint_path": CHECKPOINT,
        "canonical_checkpoint_sha256": identity.checkpoint,
        "frozen_thresholds_path": THRESHOLDS,
        "frozen_thresholds_sha256": identity.thresholds,
        "indexed_files": identity.files,
        "logical_members": len(observed),
        "pax_headers": identity.pax,
        "protected_artifacts": identity.protected,
        "evidence_verification_counts": counts,
        "unresolved_evidence_count": 0,
        "verified_payload_size": identity.payload_bytes,
        "verification": dict.fromkeys(
            (
                "source_hashes",
                "archive_structure",
                "indexed_files",
                "protected_artifacts",
                "research_lineage",
            ),
            True,
        ),
        "classification": index["classification"],
        "scientific_limitations": limitations,
        **POLICY,
    }


def validate(
    source: Path, identity: Identity = FROZEN, target: Path | None = None
) -> tuple[dict[str, Any], dict[str, tuple[int, str]]]:
    companion = read_manifest(source / COMPANION, identity.hashes[COMPANION])
    require(
        companion == f"{identity.hashes[ARCHIVE]}  {ARCHIVE}\n".encode(),
        "Invalid checksum companion",
    )
    export = parse_json(read_manifest(source / EXPORT, identity.hashes[EXPORT]))
    audit = parse_json(read_manifest(source / AUDIT, identity.hashes[AUDIT]))
    try:
        observed, docs = read_archive(source / ARCHIVE, identity, target)
        return lineage(identity, observed, docs, export, audit), observed
    except (KeyError, TypeError, AttributeError, IndexError, RecursionError) as exc:
        raise Rejected("Invalid package manifest schema") from exc
