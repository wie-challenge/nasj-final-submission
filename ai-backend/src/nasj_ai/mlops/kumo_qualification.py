"""Private K05 decision for the frozen Kumo physiological candidate."""

import argparse
import fcntl
import os
import sys
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from mlflow.exceptions import MlflowException
from pydantic import ConfigDict, Field, ValidationError, model_validator

from nasj_ai.mlops.qualification import (
    Criterion,
    CriterionResult,
    EvaluationDataRules,
    QualificationPolicy,
    evaluate_criteria,
)
from nasj_ai.mlops.registry_gate import is_research_artifact_sha256
from nasj_ai.mlops.release import (
    ReleaseVerificationError,
    TrustStore,
    verify_release_for_activation,
)
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.research.archive import JSON_LIMIT, Rejected, create_private, require
from nasj_ai.research.kumo_catalog import (
    BATCH,
    CANDIDATE,
    DEFERRED,
    VERSION,
    ResearchDescriptor,
    build_descriptor,
)
from nasj_ai.research.kumo_catalog_cli import FILENAME as CATALOG_FILE
from nasj_ai.research.kumo_catalog_cli import catalog_directory, descriptor_bytes, verify_descriptor
from nasj_ai.research.kumo_history import (
    BENCH,
    MODELS,
    RECEIPT_ID,
    RECEIPT_SHA,
    Evidence,
    build_plan,
    digest,
)
from nasj_ai.research.kumo_mlflow import DEFAULT_PACKAGE, TRACKING_URI, HistoricalTracker, loopback
from nasj_ai.research.kumo_package import ARCHIVE, AUDIT, FROZEN, GROUPS, open_regular
from nasj_ai.research.kumo_store import (
    DEFAULT_STORAGE,
    encode,
    private,
    revision,
    storage_path,
    sync_directory,
)
from nasj_ai.schemas.common import StrictModel
from nasj_ai.wellness.compatibility import (
    DEVICES,
    ChannelRequirement,
    ModelInputRequirements,
    check_compatibility,
)

DEFAULT_CATALOG = DEFAULT_STORAGE.parents[1] / "catalog"
DEFAULT_DECISIONS = DEFAULT_STORAGE.parents[1] / "qualification"
DESCRIPTOR_ID = "9b946a85869de73b5a9467db934135960e3b966ab3dd2bcdeaa3483f67e3e446"
DESCRIPTOR_SHA = "cc38d7294797f343a2ddbc746dd209bf41ecbd0529e2ff44310dc0ee1b3d6fd6"
POLICY_ID = "nasj-kumo-physiological-governance-v1"
FILENAME = "qualification-decision.json"
STAGING = ".qualification-decision.pending"
DENIED = "PRODUCTION_ACTIVATION_DENIED"
SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Outcome = Literal[
    "PASS",
    "FAIL",
    "DEFERRED",
    "NOT_ESTABLISHED",
    "NOT_PERFORMED",
    "NOT_VERIFIED",
    "NOT_QUALIFIED",
    "DENIED",
]


class Dimensions(StrictModel):
    model_config = ConfigDict(strict=True)
    static_artifact_integrity: Literal["PASS"]
    research_evidence_lineage: Literal["PASS"]
    historical_mlflow_ingestion: Literal["PASS"]
    research_catalog_verification: Literal["PASS"]
    executable_model_registration: Literal["DEFERRED"]
    exact_original_training_replay: Literal["FAIL"]
    bitwise_training_reproducibility: Literal["NOT_ESTABLISHED"]
    full_computational_reproduction: Literal["NOT_PERFORMED"]
    clean_environment_execution: Literal["NOT_PERFORMED"]
    historical_cpu_resource_targets: Literal["FAIL"]
    production_hardware_qualification: Literal["NOT_PERFORMED"]
    cpu_gpu_decision_equivalence: Literal["NOT_ESTABLISHED"]
    independent_publication_provenance: Literal["NOT_VERIFIED"]
    redistribution_permissions: Literal["NOT_VERIFIED"]
    clinical_validation: Literal["NOT_ESTABLISHED"]
    runtime_compatibility: Literal["NOT_QUALIFIED"]
    physical_device_compatibility: Literal["NOT_QUALIFIED"]
    production_approval: Literal["DENIED"]
    production_activation: Literal["DENIED"]


class Lineage(StrictModel):
    model_config = ConfigDict(strict=True)
    archive_sha256: SHA
    receipt_identity: SHA
    receipt_sha256: SHA
    batch_identity: SHA
    descriptor_identity: SHA
    descriptor_sha256: SHA
    checkpoint_sha256: SHA
    thresholds_sha256: SHA
    canonical_historical_run: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    evidence_sha256: Annotated[dict[str, SHA], Field(min_length=1)]

    @model_validator(mode="after")
    def verify_frozen_lineage(self) -> Self:
        require(
            self.archive_sha256 == FROZEN.hashes[ARCHIVE]
            and self.receipt_identity == RECEIPT_ID
            and self.receipt_sha256 == RECEIPT_SHA
            and self.checkpoint_sha256 == FROZEN.checkpoint
            and self.thresholds_sha256 == FROZEN.thresholds
            and self.batch_identity == BATCH
            and self.descriptor_identity == DESCRIPTOR_ID
            and self.descriptor_sha256 == DESCRIPTOR_SHA,
            "Invalid frozen research lineage",
        )
        return self


class Diagnostic(StrictModel):
    model_config = ConfigDict(strict=True)
    mean_latency_ms: Annotated[Decimal, Field(gt=0)]
    p95_latency_ms: Annotated[Decimal, Field(gt=0)]
    max_latency_ms: Annotated[Decimal, Field(gt=0)]
    peak_process_rss_mib: Annotated[Decimal, Field(gt=0)]
    peak_gpu_allocated_mib: Annotated[Decimal, Field(gt=0)] | None
    measured_windows: Literal[8]


class Resources(StrictModel):
    model_config = ConfigDict(strict=True)
    environment: Literal["kaggle"]
    cpu_one_thread: Diagnostic
    cpu_two_threads: Diagnostic
    t4: Diagnostic
    cpu_gpu_flag_agreement_pct: tuple[
        Annotated[Decimal, Field(ge=0, le=100)], Annotated[Decimal, Field(ge=0, le=100)]
    ]
    agreement_windows: tuple[Literal[8], Literal[8]]
    scoring_interval_ms: Literal[5000]
    process_memory_limit_mib: Literal[512]
    end_to_end_request_latency_measured: Literal[False]
    concurrent_capacity_measured: Literal[False]
    diagnostic_criteria: tuple[CriterionResult, ...]


class ScientificEvidence(StrictModel):
    model_config = ConfigDict(strict=True)
    pretrained_validation_mae: Annotated[Decimal, Field(ge=0)]
    fine_tuned_validation_mae: Annotated[Decimal, Field(ge=0)]
    internal_point_f1: dict[str, Annotated[Decimal, Field(ge=0, le=1)]]
    external_point_f1: dict[str, Annotated[Decimal, Field(ge=0, le=1)]]
    best_internal_point_f1: Literal["rolling_median_30s"]
    best_external_point_f1: Literal["rolling_median_30s"]
    internal_partition_consumed: Literal[True]
    external_partition_consumed: Literal[True]
    candidate_reference_intervals_clinically_normal: Literal[False]
    natural_flags_are_clinical_accuracy: Literal[False]
    motion_ablation_exploratory: Literal[True]


class Decision(StrictModel):
    model_config = ConfigDict(strict=True)
    schema_version: Literal["nasj.research-qualification/1"]
    decision_identity: SHA
    candidate: Literal["nasj-kumo-physiological-v1"]
    candidate_version: Literal["1.0.0"]
    production_eligibility: Literal["PRODUCTION_ACTIVATION_DENIED"]
    lineage: Lineage
    policy: QualificationPolicy
    policy_sha256: SHA
    dimensions: Dimensions
    resources: Resources
    scientific_evidence: ScientificEvidence
    device_blockers: Annotated[tuple[str, ...], Field(min_length=1)]
    release_denial_reasons: tuple[
        Literal["manifest_invalid", "research_only"], Literal["manifest_invalid", "research_only"]
    ]
    permitted_research_operations: Annotated[tuple[str, ...], Field(min_length=1)]
    prohibited_production_operations: Annotated[tuple[str, ...], Field(min_length=1)]
    limitations: Annotated[tuple[str, ...], Field(min_length=1)]
    git_head: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    implementation_sha256: SHA

    @model_validator(mode="after")
    def bind_policy_and_hash(self) -> Self:
        require(
            self.policy.policy_id == POLICY_ID
            and self.policy.status == "proposed"
            and self.policy_sha256 == self.policy.digest(),
            "Unsupported qualification policy",
        )
        require(
            is_research_artifact_sha256(self.lineage.checkpoint_sha256)
            and is_research_artifact_sha256(self.lineage.archive_sha256)
            and is_research_artifact_sha256(self.lineage.descriptor_sha256),
            "Research identity is absent from the production exclusion gate",
        )
        require(
            self.resources.diagnostic_criteria == diagnostic_criteria(self.policy, self.resources)
            and all(r.status == "fail" for r in self.resources.diagnostic_criteria),
            "Contradictory resource criteria",
        )
        require(
            digest(encode(self.model_dump(mode="json", exclude={"decision_identity"})))
            == self.decision_identity,
            "Qualification decision digest mismatch",
        )
        return self


def proposed_policy(descriptor: ResearchDescriptor) -> QualificationPolicy:
    return QualificationPolicy(
        policy_id=POLICY_ID,
        model_family=descriptor.model_family,
        intended_use="physiological_research",
        status="proposed",
        data_rules=EvaluationDataRules(
            consumed_evaluation_sets=(
                descriptor.datasets.partitions.internal_test,
                descriptor.datasets.partitions.external_evaluation,
            ),
            # Schema floor for this diagnostic policy, without an accepted independent cohort.
            min_participants=1,
        ),
        criteria=tuple(
            Criterion(
                criterion_id=f"{cpu}_{metric}",
                metric_path=f"{cpu}.{metric}",
                comparator="<=",
                threshold=limit,
                rationale=rationale,
            )
            for cpu in ("cpu_one_thread", "cpu_two_threads")
            for metric, limit, rationale in (
                ("mean_latency_ms", 5000, "Proposed scoring interval in milliseconds"),
                ("peak_process_rss_mib", 512, "Proposed process memory budget in MiB"),
            )
        ),
    )


def diagnostic_criteria(
    policy: QualificationPolicy, resources: Resources
) -> tuple[CriterionResult, ...]:
    return evaluate_criteria(
        policy,
        {
            name: {
                field: float(getattr(sample, field))
                for field in ("mean_latency_ms", "peak_process_rss_mib")
            }
            for name, sample in (
                ("cpu_one_thread", resources.cpu_one_thread),
                ("cpu_two_threads", resources.cpu_two_threads),
            )
        },
    )


def resource_record(e: Evidence, d: ResearchDescriptor, policy: QualificationPolicy) -> Resources:
    table = BENCH + "resource_summary.csv"
    rows = {(r["device"], r["cpu_threads"]): r for r in e.csv(table) if r["model"] == MODELS[1]}
    samples = {}
    for name, key in (
        ("cpu_one_thread", ("cpu", "1")),
        ("cpu_two_threads", ("cpu", "2")),
        ("t4", ("cuda:0", "1")),
    ):
        row = rows[key]
        require(row["measured_windows"] == "8", "Benchmark window count mismatch")
        samples[name] = Diagnostic(
            **{
                k: Decimal(row[k])
                for k in (
                    "mean_latency_ms",
                    "p95_latency_ms",
                    "max_latency_ms",
                    "peak_process_rss_mib",
                )
            },
            peak_gpu_allocated_mib=Decimal(row["peak_gpu_allocated_mib"])
            if row["peak_gpu_allocated_mib"]
            else None,
            measured_windows=8,
        )
    archive = d.resources
    require(
        all(
            (left.mean_latency_ms, left.peak_process_rss_mib)
            == (right.mean_latency_ms, right.peak_process_rss_mib)
            for left, right in zip(
                samples.values(),
                (archive.cpu_1_thread, archive.cpu_2_threads, archive.t4),
                strict=True,
            )
        ),
        "Benchmarks differ from K04",
    )
    resources = Resources(
        **samples,
        environment=archive.environment,
        cpu_gpu_flag_agreement_pct=(
            archive.cpu_1_thread_agreement.flag_agreement_pct,
            archive.cpu_2_threads_agreement.flag_agreement_pct,
        ),
        agreement_windows=(
            archive.cpu_1_thread_agreement.matched_windows,
            archive.cpu_2_threads_agreement.matched_windows,
        ),
        scoring_interval_ms=archive.proposed_latency_limit_ms,
        process_memory_limit_mib=archive.proposed_rss_limit_mib,
        end_to_end_request_latency_measured=False,
        concurrent_capacity_measured=False,
        diagnostic_criteria=(),
    )
    return resources.model_copy(
        update={"diagnostic_criteria": diagnostic_criteria(policy, resources)}
    )


def science(e: Evidence, descriptor: ResearchDescriptor) -> dict[str, Any]:
    stats = e.doc("manifests/kumo_finetuning_report.json")
    paths = (
        GROUPS["internal"][1] + "model_comparison.csv",
        GROUPS["external"][1] + "external_model_comparison.csv",
    )
    internal, external = (
        {row["model"]: row["synthetic_point_f1"] for row in e.csv(path)} for path in paths
    )
    require(internal.keys() == external.keys() == set(MODELS), "Incomplete frozen comparisons")
    external_report = e.doc(GROUPS["external"][0])
    require(
        external_report["natural_flagging_is_false_positive_rate"] is False
        and external_report["clinical_validation_complete"] is False,
        "Natural protocol limitations are inconsistent",
    )
    q = descriptor.qualification
    clinical_normality = descriptor.datasets.clinical_normality_verified
    return {
        "pretrained_validation_mae": str(stats["pretrained_macro_mae"]),
        "fine_tuned_validation_mae": str(stats["best_finetuned_macro_mae"]),
        "internal_point_f1": internal,
        "external_point_f1": external,
        "best_internal_point_f1": max(internal, key=lambda method: Decimal(internal[method])),
        "best_external_point_f1": max(external, key=lambda method: Decimal(external[method])),
        "internal_partition_consumed": q.internal_test_partition_consumed,
        "external_partition_consumed": q.external_evaluation_partition_consumed,
        "candidate_reference_intervals_clinically_normal": clinical_normality,
        "natural_flags_are_clinical_accuracy": False,
        "motion_ablation_exploratory": e.doc(GROUPS["ablation"][0])["exploratory_continuation"],
    }


def device_blockers(d: ResearchDescriptor) -> tuple[str, ...]:
    contract = d.archived_contract
    model = ModelInputRequirements(
        model_id=d.candidate,
        status="research_only",
        window_seconds=contract.window_s,
        channels=tuple(
            ChannelRequirement(name, unit, contract.feature_hz)
            for name, unit in zip(contract.features, contract.units, strict=True)
        ),
        execution_mode="retrospective_batch",
        missing_value_behaviour="unqualified",
        signal_quality_requirements=("aligned timestamps", "qualified channel quality"),
        preprocessing="frozen research adapter",
        runtime_dependencies=(),
        runtime_targets=(),
        limitations=d.limitations,
    )
    return check_compatibility(model, DEVICES["nasj-bracelet-phase6a"]).blockers


def release_denial(path: Path) -> str:
    try:
        verify_release_for_activation(path, trust=TrustStore(), target="python", intended_use="imu")
    except ReleaseVerificationError as exc:
        return exc.code
    raise Rejected("Research path unexpectedly passed the release gate", "SECURITY_REJECTION")


def decision_dimensions(
    d: ResearchDescriptor, resources: Resources, blockers: tuple[str, ...], denial: tuple[str, str]
) -> dict[str, Outcome]:
    q = d.qualification
    require(
        not q.production_approved
        and not q.runtime_qualification_complete
        and q.research_only
        and bool(blockers)
        and all(denial)
        and d.registration_status == DEFERRED,
        "Research eligibility evidence is contradictory",
    )
    return {
        "static_artifact_integrity": "PASS",
        "research_evidence_lineage": "PASS",
        "historical_mlflow_ingestion": "PASS",
        "research_catalog_verification": "PASS",
        "executable_model_registration": "DEFERRED",
        "exact_original_training_replay": "PASS" if q.original_training_replay_passed else "FAIL",
        "bitwise_training_reproducibility": "PASS"
        if q.bitwise_reproducibility_established
        else "NOT_ESTABLISHED",
        "full_computational_reproduction": "PASS"
        if q.full_computational_reproduction_performed
        else "NOT_PERFORMED",
        "clean_environment_execution": "PASS"
        if q.clean_environment_execution_performed
        else "NOT_PERFORMED",
        "historical_cpu_resource_targets": "PASS"
        if all(r.status == "pass" for r in resources.diagnostic_criteria)
        else "FAIL",
        "production_hardware_qualification": "PASS"
        if q.production_resource_qualification_complete
        else "NOT_PERFORMED",
        "cpu_gpu_decision_equivalence": "NOT_ESTABLISHED"
        if min(resources.cpu_gpu_flag_agreement_pct) < 100
        else "NOT_VERIFIED",
        "independent_publication_provenance": "PASS"
        if q.publication_provenance_independently_verified
        else "NOT_VERIFIED",
        "redistribution_permissions": "PASS"
        if q.dataset_redistribution_permissions_verified
        else "NOT_VERIFIED",
        "clinical_validation": "PASS" if q.clinical_validation_complete else "NOT_ESTABLISHED",
        "runtime_compatibility": "NOT_QUALIFIED",
        "physical_device_compatibility": "NOT_QUALIFIED",
        "production_approval": "DENIED",
        "production_activation": "DENIED",
    }


def implementation_fingerprint() -> str:
    root = Path(__file__).resolve().parents[1]
    files = (
        "mlops/kumo_qualification.py",
        "mlops/qualification.py",
        "mlops/registry_gate.py",
        "mlops/release.py",
        "mlops/activation.py",
        "wellness/compatibility.py",
        "wellness/tinyml/artifacts.py",
        "schemas/common.py",
    )
    return digest(encode({name: digest((root / name).read_bytes()) for name in files}))


# The original publication is immutable. Its decision is recomputed against current evidence.
_PUBLISHED_IMPLEMENTATION = "e9d8f3b4659fd6d2c39182cd42d70e9dd25e38feea8cf0285ccd6bbe56105f99"
_PUBLISHED_DECISION = "a64d98c31700575da4a56e2a46d3684727cc38a35f8c3fb443a8c4d8d323ccc0"


def build_decision(
    e: Evidence,
    d: ResearchDescriptor,
    package: Path,
    catalog: Path,
    *,
    published_implementation: str | None = None,
) -> Decision:
    policy = proposed_policy(d)
    resources = resource_record(e, d, policy)
    blockers = device_blockers(d)
    denial = (release_denial(package), release_denial(catalog))
    p, h = d.package, d.historical
    evidence_paths = (
        BENCH + "resource_summary.csv",
        BENCH + "cpu_gpu_score_agreement.csv",
        GROUPS["benchmark"][0],
        GROUPS["ablation"][0],
        GROUPS["internal"][0],
        GROUPS["external"][0],
        GROUPS["internal"][1] + "model_comparison.csv",
        GROUPS["external"][1] + "external_model_comparison.csv",
        "manifests/kumo_finetuning_report.json",
    )
    result = {
        "schema_version": "nasj.research-qualification/1",
        "candidate": CANDIDATE,
        "candidate_version": VERSION,
        "production_eligibility": DENIED,
        "lineage": {
            "archive_sha256": p.archive_sha256,
            "receipt_identity": p.receipt_identity,
            "receipt_sha256": p.receipt_sha256,
            "batch_identity": h.batch_identity,
            "descriptor_identity": d.descriptor_identity,
            "descriptor_sha256": digest(descriptor_bytes(d)),
            "checkpoint_sha256": p.checkpoint.sha256,
            "thresholds_sha256": p.thresholds.sha256,
            "canonical_historical_run": h.canonical_run_id,
            "evidence_sha256": {
                **{"artifacts/" + name: e.index[name] for name in evidence_paths},
                "original/" + AUDIT: FROZEN.hashes[AUDIT],
            },
        },
        "policy": policy.model_dump(mode="json"),
        "policy_sha256": policy.digest(),
        "dimensions": decision_dimensions(d, resources, blockers, denial),
        "resources": resources.model_dump(mode="json"),
        "scientific_evidence": science(e, d),
        "device_blockers": blockers,
        "release_denial_reasons": denial,
        "permitted_research_operations": (
            "private integrity verification",
            "historical evidence review",
            "research catalog and qualification audit",
        ),
        "prohibited_production_operations": (
            "promotion",
            "activation",
            "serving fallback",
            "serving rollback",
            "medical claims",
        ),
        "limitations": d.limitations,
        "git_head": revision(),
        "implementation_sha256": published_implementation or implementation_fingerprint(),
    }
    result["decision_identity"] = digest(encode(result))
    return Decision.model_validate_json(encode(result))


def verify_published(path: Path, expected: bytes) -> None:
    private(path, directory=False)
    with open_regular(path) as handle:
        raw = handle.read(JSON_LIMIT + 1)
    require(len(raw) <= JSON_LIMIT, "Oversized qualification decision")
    Decision.model_validate_json(raw)
    require(raw == expected, "Qualification decision differs from current verified evidence")


def publish(directory: Path, expected: bytes) -> tuple[str, bool]:
    path, stage, lock = (directory / name for name in (FILENAME, STAGING, ".lock"))
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "r+b") as handle:
        private(lock, directory=False)
        fcntl.flock(handle, fcntl.LOCK_EX)
        recovered = stage.exists() or stage.is_symlink()
        if recovered:
            private(stage, directory=False)
        if path.exists() or path.is_symlink():
            verify_published(path, expected)
            if recovered:
                stage.unlink()
                sync_directory(directory)
            return "ALREADY_EVALUATED", recovered
        if recovered:
            stage.unlink()
        try:
            with create_private(stage) as output:
                output.write(expected)
                output.flush()
                os.fsync(output.fileno())
            verify_published(stage, expected)
            stage.rename(path)
            sync_directory(directory)
        finally:
            stage.unlink(missing_ok=True)
        verify_published(path, expected)
        return "EVALUATED", recovered


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("evaluate", "verify", "status", "explain"))
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--storage", type=Path, default=DEFAULT_DECISIONS)
    parser.add_argument("--tracking-uri", default=TRACKING_URI)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        loopback(args.tracking_uri)
        package = args.package.expanduser()
        catalog = catalog_directory(args.catalog, package)
        evidence = Evidence(package)
        with redirect_stdout(sys.stderr):
            tracker = HistoricalTracker(ExperimentTracker(args.tracking_uri))
            history = tracker.execute(build_plan(evidence), "verify")
        descriptor = build_descriptor(evidence, history)
        verify_descriptor(catalog / CATALOG_FILE, descriptor_bytes(descriptor))
        store = storage_path(args.storage)
        catalog_root = catalog.parents[1]
        packages = package.resolve().parent.parent
        require(
            not any(
                store.is_relative_to(root) or root.is_relative_to(store)
                for root in (catalog_root, packages)
            ),
            "Qualification store must be separate from frozen sources",
            "SECURITY_REJECTION",
        )
        directory = storage_path(store / CANDIDATE / POLICY_ID, create=args.operation == "evaluate")
        path = directory / FILENAME
        published = False
        if path.exists() or path.is_symlink():
            private(path, directory=False)
            with open_regular(path) as handle:
                published = digest(handle.read(JSON_LIMIT + 1)) == _PUBLISHED_DECISION
        decision = build_decision(
            evidence,
            descriptor,
            package,
            catalog,
            published_implementation=_PUBLISHED_IMPLEMENTATION if published else None,
        )
        expected = encode(decision.model_dump(mode="json"))
        if published:
            verify_published(path, expected)
        result: dict[str, Any] = {
            "path": str(path),
            "sha256": digest(expected),
            "decision_identity": decision.decision_identity,
            "production_eligibility": decision.production_eligibility,
        }
        if args.operation == "evaluate":
            result["status"], result["recovered_interrupted_publication"] = publish(
                directory, expected
            )
        elif args.operation == "explain":
            result.update(status="EXPLAINED", decision=decision.model_dump(mode="json"))
            result["blocking_requirements"] = [
                "Maintain research-only identity isolation",
                "Qualify a compatible offline adapter and inputs",
                "Meet production CPU latency and process memory budgets",
                "Use fresh independent evidence under an accepted qualification policy",
                "Obtain scoped trusted human approval for an eligible release",
            ]
        elif not path.exists() and not path.is_symlink():
            raise Rejected("Qualification decision is absent", "NOT_EVALUATED")
        else:
            verify_published(path, expected)
            result["status"] = "VERIFIED"
    except Rejected as exc:
        print(encode({"status": exc.code, "error": str(exc)}).decode().rstrip(), file=sys.stderr)
        return {"SECURITY_REJECTION": 4, "NOT_EVALUATED": 6}.get(exc.code, 3)
    except (ValidationError, KeyError, TypeError, ValueError, ArithmeticError):
        print('{"status":"INVALID_DECISION_OR_EVIDENCE"}', file=sys.stderr)
        return 3
    except (OSError, MlflowException):
        print('{"status":"IO_OR_TRACKING_FAILURE"}', file=sys.stderr)
        return 5
    if args.json or args.operation == "explain":
        print(encode(result).decode().rstrip())
    else:
        print(f"{result['status']} {path}\n{decision.production_eligibility}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
