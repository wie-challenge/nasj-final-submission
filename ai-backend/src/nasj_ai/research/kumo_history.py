"""Build a privacy-minimized historical plan from the verified Kumo package."""

import csv
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .archive import JSON_LIMIT, parse_json, require
from .kumo_package import EXTERNAL, FROZEN, GROUPS, INDEX, M, V, open_regular
from .kumo_store import encode, verified_result

RECEIPT_ID = "876dabad73b74d916bb6141f1e75a51414cedf9da3bd9a96591d678b85ffbcb6"
RECEIPT_SHA = "c9e103172ba85f8586a12d6caf48a903e1cdb9c73b26bd9edf6fc929376e3792"
MODELS = (
    "kumo_pretrained",
    "kumo_finetuned_epoch_4",
    "persistence",
    "rolling_median_30s",
    "ewma_alpha_0_1",
    "linear_trend_30s",
)
ARMS = ("motion_conditioned", "physiology_only")
COHORTS = ("internal", "external")
CATEGORIES = ("AEROBIC", "ANAEROBIC", "STRESS")
SCENARIOS = ("eda_flatline", "eda_zero", "hr_missing")
PHASES = ("inside_fault", "post_fault", "pre_fault", "inside_event", "post_event", "pre_event")
RECON = "models/finetuned/nasj_kumo_physiological_v1/"
ABLATION = "models/finetuned/nasj_kumo_motion_ablation_v1/"
BENCH = V + "kumo_resource_benchmark_v1/"
UNCERTAINTY = EXTERNAL + "uncertainty/"
CIS = ("estimate", "ci95_lower", "ci95_upper")
SYNTHETIC = (
    "event_recall",
    "matched_new_event_recall",
    "reference_flag_fraction",
    "synthetic_point_f1",
)
NATURAL = ("macro_flag_fraction_valid", "pooled_flag_fraction_valid", "pooled_scoring_coverage")
TRAIN_PARAMS = (
    "seed epochs batch_size drop_last shuffle_training learning_rate optimizer weight_decay "
    "gradient_clip_norm precision learning_rate_scheduler trainable_parameters training_windows "
    "validation_windows steps_per_epoch total_optimizer_steps window_length window_stride "
    "target_horizon normalization target_channels context_channels validation_timesteps "
    "validation_seed_base validation_loss_seed_base validation_dpm_steps "
    "validation_generated_samples "
    "checkpoint_selection_metric checkpoint_selection_direction checkpoint_tie_break"
).split()


def digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def finite(value: str) -> float:
    require(
        re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", value),
        "Missing or invalid numerical metric",
    )
    result = float(value)
    require(math.isfinite(result), "Non-finite metric")
    return result


class Evidence:
    def __init__(self, package: Path) -> None:
        receipt = verified_result(package, FROZEN, "VERIFIED")
        require(
            receipt["receipt_identity"] == RECEIPT_ID and receipt["receipt_sha256"] == RECEIPT_SHA,
            "Unapproved private package receipt",
        )
        self.root = package / "artifacts"
        self.receipt = receipt["verification"]
        self.index = {row["path"]: row["sha256"] for row in parse_json(self._read(INDEX))["files"]}

    def _read(self, name: str) -> bytes:
        with open_regular(self.root / name) as handle:
            payload = handle.read(JSON_LIMIT + 1)
        require(len(payload) <= JSON_LIMIT, "Oversized historical source")
        return payload

    def data(self, name: str) -> bytes:
        payload = self._read(name)
        require(digest(payload) == self.index[name], "Historical source digest mismatch")
        return payload

    def doc(self, name: str) -> dict[str, Any]:
        return parse_json(self.data(name))

    def csv(self, name: str) -> list[dict[str, str]]:
        reader = csv.DictReader(self.data(name).decode().splitlines())
        headers = reader.fieldnames or []
        require(
            headers
            and len(set(headers)) == len(headers)
            and all(re.fullmatch("[a-z][a-z_0-9]*", h) for h in headers),
            "Invalid aggregate metric schema",
        )
        rows = list(reader)
        require(
            rows and all(None not in row and None not in row.values() for row in rows),
            "Invalid aggregate table row",
        )
        return rows


@dataclass
class Record:
    key: str
    group: str
    original_id: str
    params: dict[str, str] = field(default_factory=dict)
    sources: set[str] = field(default_factory=set)
    metrics: dict[tuple[str, int], str] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def metric(self, name: str, value: str, step: int = 0) -> None:
        key = name, step
        require(key not in self.metrics and len(name) <= 240, "Ambiguous historical metric")
        finite(value)
        self.metrics[key] = value

    def attach(
        self,
        name: str,
        row: dict[str, str],
        fields: str,
        *,
        optional: tuple[str, ...] = (),
        step: int = 0,
    ) -> None:
        for key in fields.split():
            require(key in row, f"Missing metric column: {key}")
            if row[key] or key not in optional:
                self.metric(name + "/" + key, row[key], step)

    def payload(self, hashes: dict[str, str], common: dict[str, Any]) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "historical_record": self.key,
            "group": self.group,
            "original_id": self.original_id,
            "parameters": self.params,
            "sources": {name: hashes[name] for name in sorted(self.sources)},
            "metrics": [[key, step, value] for (key, step), value in sorted(self.metrics.items())],
            "source_metadata": self.metadata,
            "provenance": common,
        }


def select(data: dict[str, Any], keys: list[str]) -> dict[str, str]:
    return {
        key: json.dumps(data[key], separators=(",", ":"))
        if not isinstance(data[key], str)
        else data[key]
        for key in keys
    }


def history(record: Record, evidence: Evidence, base: str) -> None:
    path = base + "training_history.csv"
    rows = evidence.csv(path)
    require([r["epoch"] for r in rows] == list("012345"), "Incomplete epoch history")
    for step, row in enumerate(rows):
        record.attach(
            "history/validation",
            row,
            "hr_mae eda_mae combined_mae participant_macro_mae validation_diffusion_loss "
            "mean_inference_seconds",
            step=step,
        )
        record.attach(
            "history/training",
            row,
            "optimizer_steps training_loss training_seconds mean_gradient_norm_before_clipping "
            "max_gradient_norm_before_clipping peak_gpu_allocated_mib",
            optional=tuple(row) if step == 0 else (),
            step=step,
        )
    record.sources.update((path, base + "training_history.json"))


def by_model(
    evidence: Evidence,
    methods: dict[str, Record],
    path: str,
    namespace: str,
    fields: str,
    dimensions: tuple[tuple[str, tuple[str, ...]], ...] = (),
    optional: tuple[str, ...] = (),
) -> None:
    seen = set()
    for row in evidence.csv(path):
        method = row["model"]
        require(method in methods, f"Invalid method in aggregate table: {path}")
        labels = tuple(row[key] for key, _ in dimensions)
        require(
            all(label in allowed for label, (_, allowed) in zip(labels, dimensions, strict=True)),
            "Unknown aggregate category",
        )
        record = methods[method]
        record.attach(
            "/".join((namespace, *(label.lower() for label in labels))),
            row,
            fields,
            optional=optional,
        )
        record.sources.add(path)
        seen.add(method)
    require(seen == methods.keys(), f"Missing method in aggregate table: {path}")


def methods_plan(e: Evidence) -> dict[str, Record]:
    config = M + "kumo_finetuning_experiment.json"
    train = e.doc(config)
    out = {name: Record(name, "method_comparison", name) for name in MODELS}
    pretrained = out[MODELS[0]]
    pre = M + "kumo_pretrained_baseline.json"
    pre_doc = e.doc(pre)
    pretrained.original_id = pre_doc["model"]
    pretrained.metric(
        "validation/reconstruction/frozen_training_comparator_mae",
        repr(train["pretrained_macro_mae"]),
    )
    pretrained.sources.update((pre, config, V + "pretrained_baseline/validation_scores.csv"))
    pretrained.params["evaluated_checkpoint_sha256"] = pre_doc["checkpoint_sha256"]
    fine = out[MODELS[1]]
    fine.original_id = train["experiment_id"]
    fine.params = select(train, TRAIN_PARAMS)
    report = M + "kumo_finetuning_report.json"
    results = e.doc(report)
    fine.params.update(
        selected_epoch=str(results["best_epoch"]),
        evaluated_checkpoint_sha256=results["checkpoint_hashes"]["best_finetuned_model.pth"],
    )
    fine.metric(
        "validation/reconstruction/participant_macro_mae", repr(results["best_finetuned_macro_mae"])
    )
    fine.sources.update(
        (
            config,
            report,
            RECON + "evaluation/epoch_04_validation.csv",
            RECON + "model_comparison.csv",
            M + "kumo_checkpoint_qualification.json",
        )
    )
    history(fine, e, RECON)
    baselines = {name: out[name] for name in MODELS[2:]}
    by_model(
        e,
        {MODELS[0]: pretrained, **baselines},
        V + "statistical_baselines/model_comparison.csv",
        "validation/reconstruction",
        "windows hr_mae eda_mae combined_mae median_error p95_error mean_inference_ms "
        "participant_macro_mae improvement_vs_pretrained_pct",
    )
    for record in baselines.values():
        record.sources.update(
            (
                M + "statistical_baseline_report.json",
                V + "statistical_baselines/validation_scores.csv",
            )
        )
    fields = (
        "threshold events_detected total_events event_recall matched_new_events "
        "reference_flagged_points reference_scored_points reference_flag_fraction "
        "synthetic_point_precision synthetic_point_recall synthetic_point_f1 "
        "median_detection_delay_s event_scoring_coverage"
    )
    for group, folder in (
        ("calibration", GROUPS["calibration"][1]),
        ("internal", GROUPS["internal"][1]),
        ("external", EXTERNAL + "analysis/"),
    ):
        name = "external_model_comparison.csv" if group == "external" else "model_comparison.csv"
        protocol = group + "/synthetic"
        by_model(e, out, folder + name, protocol, fields, optional=("median_detection_delay_s",))
        evaluation_path = GROUPS[group][0]
        for record in out.values():
            record.sources.add(evaluation_path)
        if group != "external":
            by_model(
                e,
                out,
                folder + "sensor_fault_comparison.csv",
                group + "/sensor_fault",
                "scheduled_points quality_rejected_points flatline_diagnostic_points "
                "physiological_flags",
                (("scenario", SCENARIOS),),
            )
    by_model(
        e,
        out,
        GROUPS["internal"][1] + "sensor_fault_recovery.csv",
        "internal/sensor_fault_recovery",
        "scheduled_points quality_rejected_points physiological_flags",
        (("scenario", SCENARIOS), ("phase", PHASES)),
    )
    by_model(
        e,
        out,
        EXTERNAL + "analysis/natural_protocol_comparison.csv",
        "external/natural",
        "scheduled_windows valid_windows flagged_windows mean_score median_score p95_score "
        "median_hr_residual median_eda_residual scoring_coverage flag_fraction_valid "
        "flag_fraction_scheduled",
        (("category", CATEGORIES),),
    )
    for table in ("external_sensor_faults", "external_sensor_fault_recovery"):
        by_model(
            e,
            out,
            EXTERNAL + "analysis/" + table + ".csv",
            "external/" + table,
            "scheduled_points valid_points flagged_points control_flagged_points matched_new_flags "
            "flatline_diagnostics rejected_points scoring_coverage flag_fraction_scheduled",
            (("scenario", SCENARIOS), ("phase", PHASES)),
        )
    by_model(
        e,
        out,
        EXTERNAL + "analysis/inference_latency.csv",
        "external/historical_inference",
        "measured_windows mean_ms median_ms p95_ms max_ms",
    )
    return out


def extra_plan(e: Evidence) -> list[Record]:
    uncertainty = Record("uncertainty", "uncertainty", "physionet_uncertainty_v1")
    report = GROUPS["uncertainty"][0]
    u = e.doc(report)
    uncertainty.params = select(
        u,
        [
            "method",
            "seed",
            "bootstrap_repetitions",
            "confidence_level",
            "training_seed_uncertainty_included",
            "multiplicity_adjusted",
        ],
    )
    uncertainty.metadata["limitations"] = u["limitations"]
    uncertainty.sources.add(report)
    for name, fields, dims in (
        (
            "synthetic_confidence_intervals",
            CIS,
            (("cohort", COHORTS), ("model", MODELS), ("metric", SYNTHETIC)),
        ),
        (
            "natural_confidence_intervals",
            CIS,
            (("category", CATEGORIES), ("model", MODELS), ("metric", NATURAL)),
        ),
        (
            "paired_kumo_comparisons",
            ("difference", *CIS[1:]),
            (("cohort", COHORTS), ("model", MODELS), ("comparator", MODELS), ("metric", SYNTHETIC)),
        ),
    ):
        path = UNCERTAINTY + name + ".csv"
        uncertainty.sources.add(path)
        for row in e.csv(path):
            labels = tuple(row[key] for key, _ in dims)
            require(
                all(label in allowed for label, (_, allowed) in zip(labels, dims, strict=True)),
                "Unknown uncertainty category",
            )
            uncertainty.attach(
                "bootstrap/" + name + "/" + "/".join(labels).lower(), row, " ".join(fields)
            )
    protocol = M + "kumo_motion_ablation_protocol_v1.json"
    protocol_doc = e.doc(protocol)
    summary_path = GROUPS["ablation"][0]
    summary_doc = e.doc(summary_path)
    summary = Record("ablation-summary", "ablation", protocol_doc["experiment_id"])
    summary.params = {"exploratory_only": "true"}
    summary.sources.update((protocol, summary_path))
    for key in (
        "motion_conditioned_mean_mae",
        "physiology_only_mean_mae",
        "physiology_only_mean_mae_reduction_pct",
        "total_ablation_optimizer_steps",
    ):
        summary.metric("ablation/" + key, repr(summary_doc[key]))
    rows = e.csv(GROUPS["ablation"][1] + "training_run_comparison.csv")
    expected = {(arm, str(seed)) for arm in ARMS for seed in (42, 43, 44)}
    require(
        len(rows) == 6 and {(r["arm"], r["seed"]) for r in rows} == expected,
        "Invalid ablation inventory",
    )
    ablations = []
    for row in rows:
        arm, seed = row["arm"], row["seed"]
        base = ABLATION + arm + "/seed_" + seed + "/"
        source = base + "training_report.json"
        doc = e.doc(source)
        record = Record(f"ablation-{arm}-{seed}", "ablation", doc["experiment_id"])
        record.params = select(doc, ["training_seed", "best_epoch", "trainable_parameters"])
        record.params.update(
            arm=arm,
            exploratory_only="true",
            evaluated_checkpoint_sha256=row["best_checkpoint_sha256"],
        )
        record.metadata["configuration"] = protocol_doc["training_configuration"]
        record.metadata["arm_configuration"] = protocol_doc["arms"][arm]
        record.attach(
            "ablation/validation",
            row,
            "best_macro_mae best_hr_mae best_eda_mae final_macro_mae "
            "improvement_vs_pretrained_pct error_ratio_vs_persistence optimizer_steps",
        )
        record.sources.update(
            (
                source,
                protocol,
                GROUPS["ablation"][1] + "training_run_comparison.csv",
                base + "run_integrity.json",
            )
        )
        history(record, e, base)
        ablations.append(record)
    resources = []
    path = BENCH + "resource_summary.csv"
    rows = e.csv(path)
    pairs = {("cpu", "1"), ("cpu", "2"), ("cuda:0", "1")}
    require(
        len(rows) == 6
        and {(r["model"], r["device"], r["cpu_threads"]) for r in rows}
        == {(m, d, t) for m in MODELS[:2] for d, t in pairs},
        "Invalid benchmark inventory",
    )
    agreement = BENCH + "cpu_gpu_score_agreement.csv"
    agreement_rows = {(r["model"], r["cpu_threads"]): r for r in e.csv(agreement)}
    bench_report = GROUPS["benchmark"][0]
    benchmark = e.doc(bench_report)
    sampling = e.doc(M + "kumo_reconstruction_policy.json")
    for row in rows:
        model, device, threads = row["model"], row["device"], row["cpu_threads"]
        original = model + "_" + device.replace(":", "_") + "_threads_" + threads
        record = Record("benchmark-" + original, "kaggle_benchmark", original)
        record.params = {
            k: row[k]
            for k in (
                "model",
                "device",
                "cpu_threads",
                "fixture_sha256",
                "python_version",
                "torch_version",
                "gpu_name",
            )
            if row[k]
        }
        record.params.update(
            select(benchmark, ["denoiser_calls_per_window", "sampling_budget_modified"])
        )
        record.params.update(
            generated_samples=str(sampling["n_samples"]), dpm_steps=str(sampling["dpm_steps"])
        )
        record.attach(
            "kaggle_benchmark",
            row,
            "measured_windows warmup_windows mean_latency_ms "
            "median_latency_ms p95_latency_ms max_latency_ms peak_process_rss_mib "
            "peak_gpu_allocated_mib statistical_group_mean_ms statistical_group_p95_ms "
            "statistical_group_measurements",
            optional=(
                "peak_gpu_allocated_mib",
                "statistical_group_mean_ms",
                "statistical_group_p95_ms",
            ),
        )
        record.sources.update((path, BENCH + original + ".json", bench_report))
        if device == "cpu":
            record.attach(
                "kaggle_benchmark/cpu_gpu_agreement",
                agreement_rows[model, threads],
                "matched_windows mean_absolute_score_difference max_absolute_score_difference "
                "flag_agreement_pct",
            )
            record.sources.add(agreement)
        resources.append(record)
    return [uncertainty, summary, *ablations, *resources]


def build_plan(e: Evidence) -> list[dict[str, Any]]:
    environment = e.doc(M + "kumo_environment_manifest.json")
    external = e.doc(M + "physionet_external_evaluation_plan_v1.json")
    policy = e.doc(M + "kumo_reconstruction_policy.json")
    refs = [
        M + name
        for name in (
            "physiological_adapter.json",
            "dataset_manifest.json",
            "physiological_feature_manifest.json",
            "participant_split_manifest.json",
            "anomaly_evaluation_protocol_v1.json",
            "physionet_feature_manifest_v1.json",
            "physionet_external_evaluation_plan_v1.json",
            "kumo_environment_manifest.json",
            "kumo_requirements_resolved.txt",
            "kumo_reconstruction_policy.json",
        )
    ]
    common = {
        "receipt_identity": RECEIPT_ID,
        "receipt_sha256": RECEIPT_SHA,
        **e.receipt,
        "execution_origin": "kaggle",
        "record_type": "historical_import",
        "upstream_commit": environment["kumo_source"]["commit"],
        "pretrained_revision": environment["pretrained_model"]["revision"],
        "environment": {
            k: environment[k] for k in ("python", "pytorch", "cuda_version", "packages")
        },
        "external_evaluation_seed": external["seed"],
        "reconstruction": {
            k: policy[k] for k in ("n_samples", "dpm_steps", "window_length", "target_horizon")
        },
        "shared_source_identities": {path: e.index[path] for path in refs},
    }
    out = []
    for record in [*methods_plan(e).values(), *extra_plan(e)]:
        item = record.payload(e.index, common)
        item["source_identity"] = digest(
            encode(
                {
                    "archive": common["archive_sha256"],
                    "key": record.key,
                    "original_id": record.original_id,
                    "seed": record.params.get("seed") or record.params.get("training_seed"),
                    "sources": item["sources"],
                    "protocols": common["shared_source_identities"],
                }
            )
        )
        out.append(item)
    return out
