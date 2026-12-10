"""Read-only K07 baseline catalog and historical evidence verification."""

import argparse
import ast
import json
import sys
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from mlflow.exceptions import MlflowException
from pydantic import Field, ValidationError, model_validator

from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.research.archive import Rejected, require
from nasj_ai.research.kumo_catalog import BATCH, HistoricalLineage, ResearchDescriptor
from nasj_ai.research.kumo_catalog_cli import DEFAULT_CATALOG
from nasj_ai.research.kumo_history import (
    BENCH,
    MODELS,
    UNCERTAINTY,
    Evidence,
    build_plan,
    digest,
)
from nasj_ai.research.kumo_mlflow import (
    DEFAULT_PACKAGE,
    EXPERIMENT,
    TRACKING_URI,
    HistoricalTracker,
    loopback,
)
from nasj_ai.research.kumo_package import EXTERNAL, GROUPS, THRESHOLDS, M, V
from nasj_ai.research.kumo_store import encode

from .audit import frozen_spec, verified_descriptor
from .baselines import (
    ALGORITHM_VERSION,
    ALPHA,
    INPUT_SCHEMA,
    LOOKBACK,
    METHODS,
    Method,
    ThresholdManifest,
)
from .features import HISTORY, HORIZON, STRIDE, WINDOW, Contract, Sha

BASELINE_SOURCE = "scripts/physiological_statistical_baselines.py"
CALIBRATION_SOURCE = "scripts/kumo_anomaly_calibration.py"
INTERNAL_SOURCE = "scripts/kumo_independent_evaluation.py"
EXTERNAL_SOURCE = "scripts/physionet_external_blind_scoring.py"
BASELINE_REPORT = M + "statistical_baseline_report.json"
VALIDATION = V + "statistical_baselines/model_comparison.csv"
INTERNAL = GROUPS["internal"][1] + "model_comparison.csv"
EXTERNAL_SYNTHETIC = EXTERNAL + "analysis/external_model_comparison.csv"
RunId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Parameter = bool | int | float
DEFINITIONS: dict[Method, tuple[str, int, dict[str, Parameter]]] = {
    "persistence": ("return history index 89 unchanged", 1, {"last_observed_value": True}),
    "rolling_median_30s": (
        "coordinate-wise median of history indices 60 through 89",
        LOOKBACK,
        {"window": LOOKBACK},
    ),
    "ewma_alpha_0_1": (
        "initialize at history index 0; update level = 0.1*x + 0.9*level through history index 89",
        HISTORY,
        {"alpha": ALPHA},
    ),
    "linear_trend_30s": (
        "fit an intercept and slope on local indices 0 through 29 from history "
        "indices 60 through 89; evaluate at local index 39",
        LOOKBACK,
        {"window": LOOKBACK, "forecast_horizon": HORIZON},
    ),
}
EVIDENCE_PATHS = (
    BASELINE_SOURCE,
    CALIBRATION_SOURCE,
    INTERNAL_SOURCE,
    EXTERNAL_SOURCE,
    BASELINE_REPORT,
    THRESHOLDS,
    M + "anomaly_evaluation_protocol_v1.json",
    M + "physionet_external_evaluation_plan_v1.json",
    M + "anomaly_independent_test_plan_v1.json",
    M + "participant_split_manifest.json",
    VALIDATION,
    INTERNAL,
    EXTERNAL_SYNTHETIC,
    GROUPS["internal"][1] + "calibration_vs_test.csv",
    GROUPS["internal"][1] + "sensor_fault_comparison.csv",
    GROUPS["internal"][1] + "sensor_fault_recovery.csv",
    EXTERNAL + "analysis/natural_protocol_comparison.csv",
    EXTERNAL + "analysis/external_sensor_faults.csv",
    EXTERNAL + "analysis/external_sensor_fault_recovery.csv",
    UNCERTAINTY + "synthetic_confidence_intervals.csv",
    UNCERTAINTY + "natural_confidence_intervals.csv",
    UNCERTAINTY + "paired_kumo_comparisons.csv",
    GROUPS["uncertainty"][0],
    BENCH + "resource_summary.csv",
    GROUPS["benchmark"][0],
    GROUPS["ablation"][0],
    M + "kumo_finetuning_report.json",
)


class BaselineReference(Contract):
    method: Method
    algorithm_version: Literal["nasj.physiological-baselines/1"]
    input_schema: Literal["nasj.kumo-engineered-physiology/1"]
    formula: str
    lookback: int
    parameters: dict[str, Parameter]
    frozen_threshold: Decimal
    validation_mean_prediction_ms: Decimal
    historical_run_id: RunId
    adapter_sha256: Sha
    threshold_sha256: Sha
    evaluation_evidence_sha256: Sha
    benchmark_evidence_sha256: Sha
    research_only: Literal[True]
    operational_qualification: Literal["PENDING"]
    future_operational_candidate: bool

    @model_validator(mode="after")
    def verify_method(self) -> Self:
        formula, lookback, parameters = DEFINITIONS[self.method]
        require(
            self.formula == formula
            and self.lookback == lookback
            and encode(self.parameters) == encode(parameters)
            and self.future_operational_candidate == (self.method == "rolling_median_30s"),
            "Altered frozen baseline definition",
        )
        require(
            self.frozen_threshold.is_finite()
            and self.frozen_threshold > 0
            and self.validation_mean_prediction_ms.is_finite()
            and self.validation_mean_prediction_ms >= 0,
            "Invalid baseline threshold or timing",
        )
        return self


class HistoricalMetrics(Contract):
    validation_macro_mae: Decimal
    internal_synthetic_point_f1: Decimal
    external_synthetic_point_f1: Decimal
    internal_event_recall: Decimal
    external_event_recall: Decimal
    internal_matched_new_events: int
    external_matched_new_event_recall: Decimal


class AuditView(Contract):
    schema_version: Literal["nasj.statistical-baseline-audit/1"]
    view_identity: Sha
    descriptor_identity: Sha
    package_sha256: Sha
    historical_batch_identity: Sha
    experiment_id: str
    methods: tuple[BaselineReference, BaselineReference, BaselineReference, BaselineReference]
    thresholds: dict[str, Decimal]
    history_observations: Literal[90]
    target_observations: Literal[10]
    window_observations: Literal[100]
    stride_seconds: Literal[5]
    score_units: Literal["feature_adapter_scaled_units"]
    comparison: Literal["strictly_greater_than"]
    reference_quantile: Decimal
    reference_quantile_method: Literal["higher"]
    historical_metrics: dict[str, HistoricalMetrics]
    evaluation_evidence: dict[str, Sha]
    consumed_partitions: tuple[Sha, Sha]
    uncertainty_run_id: RunId
    benchmark_run_ids: tuple[RunId, ...]
    production_approved: Literal[False]
    clinical_validation_complete: Literal[False]

    @model_validator(mode="after")
    def verify_view(self) -> Self:
        require(
            tuple(row.method for row in self.methods) == METHODS
            and self.thresholds.keys() == set(MODELS)
            and self.historical_metrics.keys() == set(MODELS)
            and self.historical_batch_identity == BATCH
            and all(row.frozen_threshold == self.thresholds[row.method] for row in self.methods),
            "Inconsistent historical method inventory",
        )
        require(
            digest(encode(self.model_dump(mode="json", exclude={"view_identity"})))
            == self.view_identity,
            "Baseline view identity mismatch",
        )
        return self


def validate_definitions(report: dict[str, Any]) -> None:
    expected: dict[str, Any] = {method: values[2] for method, values in DEFINITIONS.items()}
    require(
        encode(report["predictors"]) == encode(expected)
        and report["history_seconds"] == HISTORY
        and report["reconstruction_horizon"] == HORIZON
        and report["score_units"] == "feature_adapter_scaled_units"
        and report["motion_context_used_by_statistical_models"] is False,
        "Archived statistical definitions differ from K07",
    )


def verify_archived_sources(evidence: Evidence) -> None:
    # Check source parity without importing it. The SHA checks bind each source to K02.
    functions = []
    for path in (CALIBRATION_SOURCE, INTERNAL_SOURCE):
        tree = ast.parse(evidence.data(path))
        definitions = {
            node.name: ast.dump(node) for node in tree.body if isinstance(node, ast.FunctionDef)
        }
        functions.append(
            tuple(definitions[name] for name in ("statistical_predictions", "residuals"))
        )
    require(functions[0] == functions[1], "Archived calibration and internal arithmetic differ")
    external = ast.parse(evidence.data(EXTERNAL_SOURCE))
    require(
        any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "statistical_predictions"
            for node in ast.walk(external)
        ),
        "External scoring does not reference archived baseline arithmetic",
    )


def model_rows(e: Evidence, path: str) -> dict[str, dict[str, str]]:
    rows = e.csv(path)
    out = {row["model"]: row for row in rows}
    require(len(rows) == len(out), "Duplicate archived comparison method")
    return out


def verify_history_association(
    history: dict[str, Any], historical: HistoricalLineage
) -> dict[str, str]:
    history_runs = history["runs"]
    require(
        history["status"] == "VERIFIED"
        and history["experiment"] == EXPERIMENT
        and history["experiment_id"] == historical.experiment_id
        and history["batch_identity"] == BATCH
        and all(history_runs[method] == historical.evaluation_runs[method] for method in MODELS)
        and history_runs["uncertainty"] == historical.uncertainty_run
        and all(history_runs[name] == rid for name, rid in historical.resource_runs.items())
        and all(history_runs[name] == rid for name, rid in historical.ablation_runs.items()),
        "Historical experiment, batch or run association mismatch",
    )
    return dict(history_runs)


def build_view(
    evidence: Evidence,
    descriptor: ResearchDescriptor,
    history: dict[str, Any],
    tracker: HistoricalTracker,
) -> AuditView:
    frozen = frozen_spec(evidence, descriptor)
    threshold_raw = evidence.data(THRESHOLDS)
    threshold_meta = ThresholdManifest.from_frozen(threshold_raw, frozen.identity.thresholds_sha256)
    # Preserve the decimal tokens as reported by the frozen JSON and CSV documents.
    exact_thresholds = json.loads(threshold_raw, parse_float=Decimal)["thresholds"]
    values = {key: str(value) for key, value in exact_thresholds.items()}
    validate_definitions(evidence.doc(BASELINE_REPORT))
    verify_archived_sources(evidence)
    verified_refs = {path: digest(evidence.data(path)) for path in EVIDENCE_PATHS}
    historical = descriptor.historical
    history_runs = verify_history_association(history, historical)
    validation = model_rows(evidence, VALIDATION)
    internal = model_rows(evidence, INTERNAL)
    external = model_rows(evidence, EXTERNAL_SYNTHETIC)
    fine = evidence.doc(M + "kumo_finetuning_report.json")
    lookup = {}
    for model in MODELS:
        intr, extr = internal[model], external[model]
        exact = exact_thresholds[model]
        require(
            Decimal(intr["threshold"]) == Decimal(extr["threshold"]) == exact,
            f"Historical threshold differs for {model}",
        )
        mae = (
            str(fine["best_finetuned_macro_mae"])
            if model == "kumo_finetuned_epoch_4"
            else validation[model]["participant_macro_mae"]
        )
        metrics = tracker.client.get_run(history_runs[model]).data.metrics
        lookup[model] = {
            "validation_macro_mae": mae,
            "internal_synthetic_point_f1": intr["synthetic_point_f1"],
            "external_synthetic_point_f1": extr["synthetic_point_f1"],
            "internal_event_recall": intr["event_recall"],
            "external_event_recall": extr["event_recall"],
            "internal_matched_new_events": int(intr["matched_new_events"]),
            "external_matched_new_event_recall": extr["matched_new_event_recall"],
        }
        require(
            all(
                metrics[name] == float(value)
                for name, value in {
                    "validation/reconstruction/participant_macro_mae": mae,
                    "internal/synthetic/synthetic_point_f1": intr["synthetic_point_f1"],
                    "external/synthetic/synthetic_point_f1": extr["synthetic_point_f1"],
                    "internal/synthetic/threshold": intr["threshold"],
                    "external/synthetic/threshold": extr["threshold"],
                }.items()
            ),
            f"MLflow aggregate metrics differ for {model}",
        )
    baselines = []
    for entry in descriptor.baselines:
        method = entry.method
        formula, lookback, parameters = DEFINITIONS[method]
        require(
            entry.definition == parameters
            and entry.frozen_threshold == threshold_meta.thresholds.for_method(method)
            and entry.historical_run_id == history_runs[method],
            "K04 baseline metadata mismatch",
        )
        baselines.append(
            {
                "method": method,
                "algorithm_version": ALGORITHM_VERSION,
                "input_schema": INPUT_SCHEMA,
                "formula": formula,
                "lookback": lookback,
                "parameters": parameters,
                "frozen_threshold": values[method],
                "validation_mean_prediction_ms": validation[method]["mean_inference_ms"],
                "historical_run_id": history_runs[method],
                "adapter_sha256": frozen.identity.adapter_sha256,
                "threshold_sha256": frozen.identity.thresholds_sha256,
                "evaluation_evidence_sha256": digest(encode(verified_refs)),
                "benchmark_evidence_sha256": verified_refs[BENCH + "resource_summary.csv"],
                "research_only": True,
                "operational_qualification": "PENDING",
                "future_operational_candidate": entry.future_operational_candidate,
            }
        )
    result = {
        "schema_version": "nasj.statistical-baseline-audit/1",
        "descriptor_identity": descriptor.descriptor_identity,
        "package_sha256": descriptor.package.archive_sha256,
        "historical_batch_identity": history["batch_identity"],
        "experiment_id": history["experiment_id"],
        "methods": baselines,
        "thresholds": values,
        "history_observations": HISTORY,
        "target_observations": HORIZON,
        "window_observations": WINDOW,
        "stride_seconds": STRIDE,
        "score_units": "feature_adapter_scaled_units",
        "comparison": threshold_meta.comparison,
        "reference_quantile": str(threshold_meta.quantile),
        "reference_quantile_method": threshold_meta.quantile_method,
        "historical_metrics": lookup,
        "evaluation_evidence": verified_refs,
        "consumed_partitions": (
            descriptor.datasets.partitions.internal_test,
            descriptor.datasets.partitions.external_evaluation,
        ),
        "uncertainty_run_id": historical.uncertainty_run,
        "benchmark_run_ids": tuple(rid for _, rid in sorted(historical.resource_runs.items())),
        "production_approved": False,
        "clinical_validation_complete": False,
    }
    return AuditView.model_validate_json(encode(result | {"view_identity": digest(encode(result))}))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--tracking-uri", default=TRACKING_URI)
    args = parser.parse_args(argv)
    try:
        loopback(args.tracking_uri)
        package = args.package.expanduser()
        evidence = Evidence(package)
        descriptor = verified_descriptor(package, args.catalog.expanduser())
        with redirect_stdout(sys.stderr):
            tracker = HistoricalTracker(ExperimentTracker(args.tracking_uri))
            history = tracker.execute(build_plan(evidence), "verify")
            view = build_view(evidence, descriptor, history, tracker)
    except (
        Rejected,
        ValidationError,
        KeyError,
        TypeError,
        ValueError,
        SyntaxError,
        ArithmeticError,
    ):
        print('{"status":"INVALID_BASELINE_EVIDENCE"}', file=sys.stderr)
        return 3
    except (OSError, MlflowException):
        print('{"status":"IO_OR_TRACKING_FAILURE"}', file=sys.stderr)
        return 5
    print(
        encode({"status": "BASELINE_EVIDENCE_VERIFIED", **view.model_dump(mode="json")})
        .decode()
        .rstrip()
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
