"""Strict catalog record for the frozen physiological research candidate."""

from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import ConfigDict, Field, model_validator

from nasj_ai.schemas.common import StrictModel

from .archive import parse_json, require, safe_path
from .kumo_history import BENCH, MODELS, RECEIPT_ID, RECEIPT_SHA, Evidence, digest
from .kumo_mlflow import EXPERIMENT
from .kumo_package import AUDIT, CHECKPOINT, FROZEN, GROUPS, THRESHOLDS, M, read_manifest
from .kumo_store import encode, revision

CANDIDATE = "nasj-kumo-physiological-v1"
VERSION = "1.0.0"
RESERVED_NAMESPACE = "nasj-wellness-physiological-anomaly-detector-research"
DEFERRED = "EXECUTABLE_MODEL_REGISTRATION_DEFERRED"
BATCH = "50ce7603d38c1ce6d7b87b0402b5802e00c910491d4fe788e1a4b164d3a1d911"
BASELINES = MODELS[2:]
FEATURES = ("hr_bpm", "eda_us", "motion_energy_g", "acc_magnitude_g")
UNITS = ("bpm", "microsiemens", "g", "g")
LEGAL_RUN = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class CatalogModel(StrictModel):
    model_config = ConfigDict(strict=True)


class FileReference(CatalogModel):
    path: str
    sha256: SHA

    @model_validator(mode="after")
    def private_path(self) -> Self:
        require(safe_path(self.path).startswith("artifacts/"), "Invalid private evidence reference")
        return self


class PackageLineage(CatalogModel):
    version: Literal["1.0.0"]
    archive_sha256: SHA
    receipt_identity: SHA
    receipt_sha256: SHA
    checkpoint: FileReference
    thresholds: FileReference
    config: FileReference
    adapter: FileReference
    reconstruction_policy: FileReference
    environment: FileReference
    dependencies: FileReference
    evaluation_protocol: FileReference
    upstream_git_revision: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    pretrained_revision: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    selected_epoch: Literal[4]

    @model_validator(mode="after")
    def frozen_identities(self) -> Self:
        require(
            self.archive_sha256 == FROZEN.hashes["nasj_kumo_research_v1.tar.gz"]
            and self.receipt_identity == RECEIPT_ID
            and self.receipt_sha256 == RECEIPT_SHA,
            "Frozen source receipt mismatch",
        )
        require(
            self.checkpoint
            == FileReference(path="artifacts/" + CHECKPOINT, sha256=FROZEN.checkpoint)
            and self.thresholds
            == FileReference(path="artifacts/" + THRESHOLDS, sha256=FROZEN.thresholds),
            "Frozen checkpoint or thresholds mismatch",
        )
        return self


class HistoricalLineage(CatalogModel):
    experiment_name: Literal["nasj/wellness/physiological-anomaly-detection"]
    experiment_id: Annotated[str, Field(pattern=r"^[0-9]+$")]
    batch_identity: SHA
    canonical_run_id: LEGAL_RUN
    evaluation_runs: dict[str, LEGAL_RUN]
    uncertainty_run: LEGAL_RUN
    resource_runs: dict[str, LEGAL_RUN]
    ablation_runs: dict[str, LEGAL_RUN]

    @model_validator(mode="after")
    def inventory(self) -> Self:
        require(self.batch_identity == BATCH, "Frozen K03 batch mismatch")
        require(
            set(self.evaluation_runs) == set(MODELS)
            and self.evaluation_runs[MODELS[1]] == self.canonical_run_id
            and len(self.resource_runs) == 6
            and len(self.ablation_runs) == 7,
            "Incomplete historical run mapping",
        )
        require(
            len(
                {
                    *self.evaluation_runs.values(),
                    self.uncertainty_run,
                    *self.resource_runs.values(),
                    *self.ablation_runs.values(),
                }
            )
            == 20,
            "Duplicate historical run IDs",
        )
        return self


class Dataset(CatalogModel):
    name: str
    version: str
    doi: str
    manifest: FileReference
    features: FileReference


class Partitions(CatalogModel):
    train: SHA
    validation: SHA
    internal_test: SHA
    external_evaluation: SHA


class DatasetLineage(CatalogModel):
    primary: Dataset
    external: Dataset
    split_manifest: FileReference
    external_evaluation_plan: FileReference
    partitions: Partitions
    reference_addendum: FileReference
    reference_interval_status: Literal["candidate_not_ground_truth"]
    exact_export_alignment_verified: Literal[False]
    clinical_normality_verified: Literal[False]


class ArchivedContract(CatalogModel):
    features: tuple[
        Literal["hr_bpm"], Literal["eda_us"], Literal["motion_energy_g"], Literal["acc_magnitude_g"]
    ]
    units: tuple[Literal["bpm"], Literal["microsiemens"], Literal["g"], Literal["g"]]
    targets: tuple[Literal["hr_bpm"], Literal["eda_us"]]
    motion_context: tuple[Literal["motion_energy_g"], Literal["acc_magnitude_g"]]
    feature_hz: Literal[1]
    window_s: Literal[100]
    history_s: Literal[90]
    target_s: Literal[10]
    scoring_stride_s: Literal[5]
    engineered_features: Literal[4]
    padded_channels: Literal[40]
    reconstruction_samples: Literal[3]
    dpm_solver_steps: Literal[20]
    parameters: Literal[2439169]
    scaler_fit_partition: Literal["train"]
    padding_observed: Literal[False]
    padding_scored: Literal[False]


class Qualification(CatalogModel):
    research_only: Literal[True]
    production_approved: Literal[False]
    clinical_validation_complete: Literal[False]
    public_redistribution_approved: Literal[False]
    runtime_qualification_complete: Literal[False]
    original_training_replay_passed: Literal[False]
    bitwise_reproducibility_established: Literal[False]
    full_computational_reproduction_performed: Literal[False]
    clean_environment_execution_performed: Literal[False]
    internal_test_partition_consumed: Literal[True]
    external_evaluation_partition_consumed: Literal[True]
    publication_provenance_independently_verified: Literal[False]
    dataset_redistribution_permissions_verified: Literal[False]
    production_resource_qualification_complete: Literal[False]


class Benchmark(CatalogModel):
    mean_latency_ms: Annotated[Decimal, Field(gt=0)]
    peak_process_rss_mib: Annotated[Decimal, Field(gt=0)]


class Agreement(CatalogModel):
    flag_agreement_pct: Annotated[Decimal, Field(ge=0, le=100)]
    matched_windows: Literal[8]


class ResourceEvidence(CatalogModel):
    environment: Literal["kaggle"]
    proposed_latency_limit_ms: Literal[5000]
    proposed_rss_limit_mib: Literal[512]
    cpu_1_thread: Benchmark
    cpu_2_threads: Benchmark
    t4: Benchmark
    cpu_1_thread_agreement: Agreement
    cpu_2_threads_agreement: Agreement
    cpu_exceeds_both_limits: Literal[True]
    summary: FileReference
    agreement: FileReference

    @model_validator(mode="after")
    def verify_cpu_limits(self) -> Self:
        require(
            all(
                b.mean_latency_ms > self.proposed_latency_limit_ms
                and b.peak_process_rss_mib > self.proposed_rss_limit_mib
                for b in (self.cpu_1_thread, self.cpu_2_threads)
            ),
            "CPU budget evidence mismatch",
        )
        return self


class Baseline(CatalogModel):
    method: Literal["persistence", "rolling_median_30s", "ewma_alpha_0_1", "linear_trend_30s"]
    definition: dict[
        Literal["last_observed_value", "window", "alpha", "forecast_horizon"], bool | int | float
    ]
    frozen_threshold: Annotated[float, Field(allow_inf_nan=False)]
    historical_run_id: LEGAL_RUN
    future_operational_candidate: bool


class Implementation(CatalogModel):
    git_head: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    source_sha256: SHA


class ResearchDescriptor(CatalogModel):
    schema_version: Literal["nasj.research-model/1"]
    candidate: Literal["nasj-kumo-physiological-v1"]
    candidate_version: Literal["1.0.0"]
    descriptor_identity: SHA
    model_domain: Literal["physiological_anomaly_research"]
    model_family: Literal["NVIDIA Kumo-Anomaly"]
    purpose: Literal["historical physiological anomaly research"]
    classification: Literal["private_research_only"]
    artifact_format: Literal["pytorch_checkpoint_pth"]
    executability: Literal["unqualified_research_artifact"]
    reserved_mlflow_namespace: Literal["nasj-wellness-physiological-anomaly-detector-research"]
    registration_status: Literal["EXECUTABLE_MODEL_REGISTRATION_DEFERRED"]
    executable_registry_version: None
    production_release_version: None
    package: PackageLineage
    historical: HistoricalLineage
    datasets: DatasetLineage
    archived_contract: ArchivedContract
    qualification: Qualification
    resources: ResourceEvidence
    baselines: tuple[Baseline, Baseline, Baseline, Baseline]
    baseline_definition_source: FileReference
    baseline_implementation_source: FileReference
    limitations: tuple[str, ...]
    implementation: Implementation

    @model_validator(mode="after")
    def validate_catalog(self) -> Self:
        require(
            tuple(b.method for b in self.baselines) == BASELINES
            and all(
                b.historical_run_id == self.historical.evaluation_runs[b.method]
                and b.future_operational_candidate == (b.method == "rolling_median_30s")
                for b in self.baselines
            ),
            "Invalid baseline catalog",
        )
        fields = self.model_dump(mode="json", exclude={"descriptor_identity"})
        require(digest(encode(fields)) == self.descriptor_identity, "Descriptor digest mismatch")
        return self


def implementation() -> dict[str, str]:
    root = Path(__file__).resolve().parent
    sources = (*sorted(root.glob("*.py")), root.parent / "schemas/common.py")
    hashes = {p.relative_to(root.parent).as_posix(): digest(p.read_bytes()) for p in sources}
    return {"git_head": revision(), "source_sha256": digest(encode(hashes))}


def resource_evidence(evidence: Evidence) -> dict[str, Any]:
    summary = BENCH + "resource_summary.csv"
    agreement = BENCH + "cpu_gpu_score_agreement.csv"
    records = {
        (r["device"], r["cpu_threads"]): r for r in evidence.csv(summary) if r["model"] == MODELS[1]
    }
    agreement_rows = {
        r["cpu_threads"]: r for r in evidence.csv(agreement) if r["model"] == MODELS[1]
    }
    report = evidence.doc(GROUPS["benchmark"][0])
    return {
        "environment": report["benchmark_environment"],
        "summary": ref(evidence, summary),
        "agreement": ref(evidence, agreement),
        "proposed_latency_limit_ms": 5000,
        "proposed_rss_limit_mib": 512,
        "cpu_exceeds_both_limits": True,
        **{
            name: {k: records[device][k] for k in ("mean_latency_ms", "peak_process_rss_mib")}
            for name, device in (
                ("cpu_1_thread", ("cpu", "1")),
                ("cpu_2_threads", ("cpu", "2")),
                ("t4", ("cuda:0", "1")),
            )
        },
        **{
            f"cpu_{threads}_thread{'s' if threads == '2' else ''}_agreement": {
                "flag_agreement_pct": row["flag_agreement_pct"],
                "matched_windows": int(row["matched_windows"]),
            }
            for threads, row in agreement_rows.items()
        },
    }


def ref(evidence: Evidence, name: str) -> dict[str, str]:
    return {"path": "artifacts/" + name, "sha256": evidence.index[name]}


def contract(evidence: Evidence, config: dict[str, Any]) -> dict[str, Any]:
    adapter = evidence.doc(M + "physiological_adapter.json")
    policy = evidence.doc(M + "kumo_reconstruction_policy.json")
    protocol = evidence.doc(M + "anomaly_evaluation_protocol_v1.json")
    features = evidence.doc(M + "physiological_feature_manifest.json")
    validated = evidence.doc(M + "kumo_model_validation.json")
    train = evidence.doc(M + "kumo_finetuning_report.json")
    require(
        tuple(adapter["columns"]) == tuple(protocol["features"]) == FEATURES
        and adapter["target_columns"] == policy["targets"] == features["physiological_targets"]
        and adapter["context_columns"] == policy["context"] == features["motion_context"]
        and adapter["target_dim"] == config["model"]["target_dim"] == validated["target_dim"]
        and protocol["window_length"]
        == adapter["window_length"]
        == policy["window_length"]
        == config["dataset"]["window_length"]
        == validated["window_length"]
        and protocol["target_horizon"] == policy["target_horizon"] == validated["split"]
        and policy["n_samples"] == protocol["sampling"]["n_samples"]
        and policy["dpm_steps"] == protocol["sampling"]["dpm_steps"]
        and validated["parameter_count"] == train["trainable_parameters"],
        "Archived contract mismatch",
    )
    return {
        "features": adapter["columns"],
        "units": UNITS,
        "targets": policy["targets"],
        "motion_context": policy["context"],
        "feature_hz": features["sampling_hz"],
        "window_s": policy["window_length"],
        "history_s": policy["window_length"] - policy["target_horizon"],
        "target_s": policy["target_horizon"],
        "scoring_stride_s": protocol["score_stride_s"],
        "engineered_features": adapter["input_dim"],
        "padded_channels": adapter["target_dim"],
        "reconstruction_samples": policy["n_samples"],
        "dpm_solver_steps": policy["dpm_steps"],
        "parameters": validated["parameter_count"],
        "scaler_fit_partition": adapter["fit_partition"],
        "padding_observed": adapter["padding_observed"],
        "padding_scored": adapter["padding_scored"],
    }


def datasets(evidence: Evidence) -> dict[str, Any]:
    primary_path, external_path = M + "dataset_manifest.json", M + "physionet_acquisition_v1.json"
    primary, external = evidence.doc(primary_path), evidence.doc(external_path)
    addendum_path = M + "reference_provenance_addendum_v1.json"
    addendum = evidence.doc(addendum_path)
    primary_features = M + "physiological_feature_manifest.json"
    split = M + "participant_split_manifest.json"
    manifest = evidence.doc(split)
    require(
        manifest["feature_manifest_sha256"] == evidence.index[primary_features],
        "Split lineage mismatch",
    )
    roles = {"train": "train", "validation": "validation", "internal_test": "test"}
    partitions = {
        name: digest(encode({"split_manifest_sha256": evidence.index[split], "role": role}))
        for name, role in roles.items()
    }
    external_plan = M + "physionet_external_evaluation_plan_v1.json"
    partitions["external_evaluation"] = digest(
        encode(
            {
                "plan_sha256": evidence.index[external_plan],
                "role": "external_evaluation",
            }
        )
    )
    return {
        "primary": {
            "name": primary["dataset"],
            "version": primary["version"],
            "doi": primary["doi"],
            "manifest": ref(evidence, primary_path),
            "features": ref(evidence, primary_features),
        },
        "external": {
            "name": external["dataset"],
            "version": external["version"],
            "doi": external["dataset_doi"],
            "manifest": ref(evidence, external_path),
            "features": ref(evidence, M + "physionet_feature_manifest_v1.json"),
        },
        "split_manifest": ref(evidence, split),
        "external_evaluation_plan": ref(evidence, external_plan),
        "partitions": partitions,
        "reference_addendum": ref(evidence, addendum_path),
        "reference_interval_status": evidence.doc(primary_features)["reference_policy"]["status"],
        "exact_export_alignment_verified": addendum["exact_export_alignment_verified"],
        "clinical_normality_verified": addendum["clinical_normality_verified"],
    }


def historical(verified: Mapping[str, Any]) -> dict[str, Any]:
    require(
        verified.get("status") == "VERIFIED"
        and verified.get("batch_identity") == BATCH
        and verified.get("experiment") == EXPERIMENT,
        "K03 history must be verified",
    )
    runs = verified["runs"]
    require(
        set(MODELS) <= runs.keys() and "uncertainty" in runs and len(runs) == 20,
        "Missing historical run",
    )
    return {
        "experiment_name": verified["experiment"],
        "experiment_id": verified["experiment_id"],
        "batch_identity": verified["batch_identity"],
        "canonical_run_id": runs[MODELS[1]],
        "evaluation_runs": {key: runs[key] for key in MODELS},
        "uncertainty_run": runs["uncertainty"],
        "resource_runs": {key: rid for key, rid in runs.items() if key.startswith("benchmark-")},
        "ablation_runs": {key: rid for key, rid in runs.items() if key.startswith("ablation-")},
    }


def build_descriptor(evidence: Evidence, verified: Mapping[str, Any]) -> ResearchDescriptor:
    lineage = historical(verified)
    config_path = M + "kumo_effective_config.yaml"
    baseline_doc = M + "statistical_baseline_report.json"
    predictors = evidence.doc(baseline_doc)["predictors"]
    thresholds = evidence.doc(THRESHOLDS)["thresholds"]
    env_path = M + "kumo_environment_manifest.json"
    env = evidence.doc(env_path)
    # K02 verified this privately stored original. Parse the same archived audit field names.

    audit = parse_json(
        read_manifest(evidence.root.parent / "original" / AUDIT, FROZEN.hashes[AUDIT])
    )
    internal = evidence.doc(GROUPS["internal"][0])
    external = evidence.doc(GROUPS["external"][0])
    benchmark = evidence.doc(GROUPS["benchmark"][0])
    receipt = evidence.receipt
    result = {
        "schema_version": "nasj.research-model/1",
        "candidate": CANDIDATE,
        "candidate_version": VERSION,
        "model_domain": "physiological_anomaly_research",
        "model_family": "NVIDIA Kumo-Anomaly",
        "purpose": "historical physiological anomaly research",
        "classification": receipt["classification"],
        "artifact_format": "pytorch_checkpoint_pth",
        "executability": "unqualified_research_artifact",
        "reserved_mlflow_namespace": RESERVED_NAMESPACE,
        "registration_status": DEFERRED,
        "executable_registry_version": None,
        "production_release_version": None,
        "package": {
            "version": receipt["package_version"],
            "archive_sha256": receipt["archive_sha256"],
            "receipt_identity": RECEIPT_ID,
            "receipt_sha256": RECEIPT_SHA,
            "checkpoint": ref(evidence, CHECKPOINT),
            "thresholds": ref(evidence, THRESHOLDS),
            "config": ref(evidence, config_path),
            "adapter": ref(evidence, M + "physiological_adapter.json"),
            "reconstruction_policy": ref(evidence, M + "kumo_reconstruction_policy.json"),
            "environment": ref(evidence, env_path),
            "dependencies": ref(evidence, M + "kumo_requirements_resolved.txt"),
            "evaluation_protocol": ref(evidence, M + "anomaly_evaluation_protocol_v1.json"),
            "upstream_git_revision": env["kumo_source"]["commit"],
            "pretrained_revision": env["pretrained_model"]["revision"],
            "selected_epoch": evidence.doc(M + "kumo_finetuning_report.json")["best_epoch"],
        },
        "historical": lineage,
        "datasets": datasets(evidence),
        "archived_contract": contract(evidence, yaml.safe_load(evidence.data(config_path))),
        "qualification": {
            **{
                k: audit[k]
                for k in (
                    "production_approved",
                    "clinical_validation_complete",
                    "public_redistribution_approved",
                    "bitwise_reproducibility_established",
                    "clean_environment_execution_performed",
                    "publication_provenance_independently_verified",
                    "dataset_redistribution_permissions_verified",
                )
            },
            "research_only": receipt["research_only"],
            "runtime_qualification_complete": receipt["runtime_qualification_complete"],
            "original_training_replay_passed": audit["original_training_replay_gate_passed"],
            "full_computational_reproduction_performed": audit[
                "end_to_end_computational_reproduction_performed"
            ],
            "internal_test_partition_consumed": internal["test_partition_consumed"],
            "external_evaluation_partition_consumed": external["external_evaluation_complete"],
            "production_resource_qualification_complete": benchmark[
                "production_resource_qualification_complete"
            ],
        },
        "resources": resource_evidence(evidence),
        "baselines": [
            {
                "method": method,
                "definition": predictors[method],
                "frozen_threshold": thresholds[method],
                "historical_run_id": lineage["evaluation_runs"][method],
                "future_operational_candidate": method == "rolling_median_30s",
            }
            for method in BASELINES
        ],
        "baseline_definition_source": ref(evidence, baseline_doc),
        "baseline_implementation_source": ref(
            evidence, "scripts/physiological_statistical_baselines.py"
        ),
        "limitations": receipt["scientific_limitations"],
        "implementation": implementation(),
    }
    result["descriptor_identity"] = digest(encode(result))
    return ResearchDescriptor.model_validate_json(encode(result))
