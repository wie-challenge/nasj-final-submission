"""Read-only verification of the frozen K06 interface inputs and environment evidence."""

import argparse
import sys
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from nasj_ai.mlops.kumo_qualification import DESCRIPTOR_ID, DESCRIPTOR_SHA
from nasj_ai.research.archive import JSON_LIMIT, Rejected, require
from nasj_ai.research.kumo_catalog import ResearchDescriptor
from nasj_ai.research.kumo_catalog_cli import DEFAULT_CATALOG, FILENAME, catalog_directory
from nasj_ai.research.kumo_history import Evidence, digest
from nasj_ai.research.kumo_mlflow import DEFAULT_PACKAGE
from nasj_ai.research.kumo_package import CHECKPOINT, THRESHOLDS, open_regular
from nasj_ai.research.kumo_store import encode, private

from .features import (
    CHANNELS,
    FEATURES,
    HORIZON,
    STRIDE,
    WINDOW,
    FrozenPreprocessing,
    RuntimeIdentity,
)
from .runtime import DPM_STEPS, SAMPLES

UPSTREAM = "ad459475d1302fc8365e7117e39837a8ecb6a7e3"
PRETRAINED = "5724bc9d0459c1cc8b114a67288925298ed380c8"
UPSTREAM_ADAPTER_SHA256 = "42baab03437c4da9e3310e41e94c4aea002fe853c57441976d4a1dbeb762fcb9"
M = "manifests/"


def verified_descriptor(package: Path, catalog: Path) -> ResearchDescriptor:
    descriptor_path = catalog_directory(catalog, package) / FILENAME
    private(descriptor_path, directory=False)
    with open_regular(descriptor_path) as file:
        raw = file.read(JSON_LIMIT + 1)
    require(
        len(raw) <= JSON_LIMIT and digest(raw) == DESCRIPTOR_SHA, "K04 descriptor hash mismatch"
    )
    descriptor = ResearchDescriptor.model_validate_json(raw)
    require(descriptor.descriptor_identity == DESCRIPTOR_ID, "K04 descriptor identity mismatch")
    return descriptor


def frozen_spec(e: Evidence, d: ResearchDescriptor) -> FrozenPreprocessing:
    lineage = d.package
    paths = (
        lineage.adapter,
        lineage.reconstruction_policy,
        lineage.thresholds,
        lineage.config,
        lineage.environment,
        lineage.dependencies,
        lineage.evaluation_protocol,
    )
    for ref in paths:
        require(
            digest(e.data(ref.path.removeprefix("artifacts/"))) == ref.sha256,
            "Descriptor metadata digest mismatch",
        )
    require(
        e.index[CHECKPOINT] == lineage.checkpoint.sha256
        and lineage.upstream_git_revision == UPSTREAM
        and lineage.pretrained_revision == PRETRAINED,
        "Frozen runtime lineage mismatch",
    )
    adapter = e.doc(lineage.adapter.path.removeprefix("artifacts/"))
    policy = e.doc(lineage.reconstruction_policy.path.removeprefix("artifacts/"))
    protocol = e.doc(lineage.evaluation_protocol.path.removeprefix("artifacts/"))
    thresholds = e.doc(THRESHOLDS)
    external = e.doc(M + "physionet_external_evaluation_plan_v1.json")
    require(
        adapter["version"] == 1
        and adapter["dtype"] == "float32"
        and adapter["seed"] == 42
        and adapter["uses_pca"] is False
        and adapter["fit_partition"] == "train"
        and adapter["pca_components"] is None
        and adapter["pca_mean"] is None
        and adapter["padding_observed"] is False
        and adapter["padding_scored"] is False
        and adapter["target_dim"] == CHANNELS
        and adapter["input_dim"] == len(FEATURES)
        and tuple(adapter["columns"]) == FEATURES
        and tuple(adapter["target_columns"]) == FEATURES[:2]
        and tuple(adapter["context_columns"]) == FEATURES[2:],
        "Unsupported frozen feature adapter",
    )
    require(
        policy["normalization"] == "condition_only_global_v1"
        and policy["sampler"] == "upstream_dpm_solver_with_padding_mask"
        and policy["sample_aggregation"] == "median"
        and policy["scored_position"] == "latest_completed_observation"
        and policy["score"] == "mean_absolute_physiological_residual"
        and policy["score_units"] == "feature_adapter_scaled_units"
        and policy["n_samples"] == protocol["sampling"]["n_samples"] == SAMPLES
        and policy["dpm_steps"] == protocol["sampling"]["dpm_steps"] == DPM_STEPS
        and policy["window_length"]
        == adapter["window_length"]
        == protocol["window_length"]
        == WINDOW
        and policy["target_horizon"] == protocol["target_horizon"] == HORIZON
        and protocol["score_stride_s"] == STRIDE
        and protocol["first_scored_position"] == WINDOW - 1,
        "Unsupported frozen scoring semantics",
    )
    require(
        thresholds["protocol_sha256"] == lineage.evaluation_protocol.sha256
        and thresholds["comparison"] == "strictly_greater_than"
        and external["threshold_comparison"] == thresholds["comparison"]
        and external["thresholds"] == thresholds["thresholds"]
        and external["natural_evaluation"]["quality_policy"] == "all_100_rows_multivariate_valid",
        "Frozen thresholds or external quality lineage mismatch",
    )
    return FrozenPreprocessing(
        identity=RuntimeIdentity(
            checkpoint_sha256=lineage.checkpoint.sha256,
            adapter_sha256=lineage.adapter.sha256,
            reconstruction_policy_sha256=lineage.reconstruction_policy.sha256,
            thresholds_sha256=lineage.thresholds.sha256,
            config_sha256=lineage.config.sha256,
        ),
        minimum=tuple(adapter["min"]),
        maximum=tuple(adapter["max"]),
        scale_factor=adapter["scale_factor"],
        threshold=thresholds["thresholds"]["kumo_finetuned_epoch_4"],
    )


def audit(package: Path, catalog: Path, upstream_adapter: Path | None) -> dict[str, Any]:
    e = Evidence(package)
    descriptor = verified_descriptor(package, catalog)
    frozen = frozen_spec(e, descriptor)
    if upstream_adapter is not None:
        with open_regular(upstream_adapter) as source:
            raw = source.read(JSON_LIMIT + 1)
        require(
            len(raw) <= JSON_LIMIT and digest(raw) == UPSTREAM_ADAPTER_SHA256,
            "Cached upstream adapter source differs from the pinned Git blob",
        )
    smoke = e.doc(M + "kumo_environment_manifest.json")
    archived = e.doc(M + "kumo_model_validation.json")
    resolved = e.data(M + "kumo_requirements_resolved.txt").decode().splitlines()
    require("torch==" + archived["pytorch"] in resolved, "Resolved runtime differs from archive")
    return {
        "status": "ARCHIVED_CONTRACT_VERIFIED",
        "runtime": "ACTUAL_KUMO_RUNTIME_QUALIFICATION_PENDING",
        "registration": descriptor.registration_status,
        "production": "PRODUCTION_ACTIVATION_DENIED",
        "checkpoint_deserialized": False,
        "descriptor_identity": descriptor.descriptor_identity,
        "frozen_preprocessing": frozen.identity.model_dump(),
        "score_threshold": frozen.threshold,
        "archived_contract": descriptor.archived_contract.model_dump(),
        "environment": {
            "upstream_git_revision": UPSTREAM,
            "pretrained_revision": PRETRAINED,
            "cached_adapter_source_verified": upstream_adapter is not None,
            "reference_python": archived["python"],
            "reference_pytorch": archived["pytorch"],
            "reference_cuda": archived["cuda"],
            "reference_gpu": archived["gpu"],
            "initial_smoke_python": smoke["python"],
            "initial_smoke_pytorch": smoke["pytorch"],
            "initial_smoke_cuda": smoke["cuda_version"],
            "resolved_requirements_sha256": descriptor.package.dependencies.sha256,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--upstream-adapter", type=Path, help="Existing local pinned source file")
    args = parser.parse_args(argv)
    try:
        report = audit(args.package.expanduser(), args.catalog.expanduser(), args.upstream_adapter)
    except (Rejected, ValidationError, ValueError, TypeError, KeyError, OSError):
        print('{"status":"FROZEN_CONTRACT_VERIFICATION_FAILED"}', file=sys.stderr)
        return 3
    print(encode(report).decode().rstrip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
