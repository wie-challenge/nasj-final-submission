#!/usr/bin/env python3
"""Fail-closed engineering qualification for Kumo Phase 2B evidence.

This runner evaluates the diagnostic record only. It cannot return independent qualification or
operational approval, and missing fields never default to a pass.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import yaml


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _get(value: dict[str, Any], *path: str) -> Any:
    node: Any = value
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def qualify(
    report_path: Path,
    comparison_path: Path,
    policy_path: Path,
    feature_schema_path: Path,
    inference_config_path: Path,
) -> dict[str, Any]:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    comparison = json.loads(comparison_path.read_text(encoding="utf-8"))
    policy = yaml.safe_load(policy_path.read_text(encoding="utf-8"))
    feature_schema = json.loads(feature_schema_path.read_text(encoding="utf-8"))
    inference_config = yaml.safe_load(inference_config_path.read_text(encoding="utf-8"))
    policy_digest = _sha256(policy_path)
    required = (
        ("checkpoint.sha256", _get(report, "checkpoint", "sha256")),
        (
            "sdk_inference_configuration.sdk_version",
            _get(report, "sdk_inference_configuration", "sdk_version"),
        ),
        ("input.feature_order", _get(report, "input", "feature_order")),
        ("evaluation_metrics.f1", _get(report, "evaluation_metrics", "f1")),
        (
            "evaluation_metrics.event_metrics.event_recall",
            _get(report, "evaluation_metrics", "event_metrics", "event_recall"),
        ),
        ("evaluation_inference.peak_rss_mib", _get(report, "evaluation_inference", "peak_rss_mib")),
        (
            "evaluation_inference.throughput_rows_per_second",
            _get(report, "evaluation_inference", "throughput_rows_per_second"),
        ),
        (
            "causal_prefix_sdk_replay.scores_identical_with_fixed_seed",
            _get(report, "causal_prefix_sdk_replay", "scores_identical_with_fixed_seed"),
        ),
        (
            "retrospective_future_perturbation.future_context_affects_past_inputs",
            _get(report, "retrospective_future_perturbation", "future_context_affects_past_inputs"),
        ),
    )
    missing = [name for name, value in required if value is None]

    policy_acceptance = policy.get("primary_acceptance", {})
    resource_acceptance = policy.get("resource_acceptance", {})
    policy_requirements = (
        (
            "primary_acceptance.kumo_event_recall_min",
            policy_acceptance.get("kumo_event_recall_min"),
        ),
        (
            "primary_acceptance.kumo_false_alerts_per_observation_hour_max",
            policy_acceptance.get("kumo_false_alerts_per_observation_hour_max"),
        ),
        (
            "primary_acceptance.kumo_point_f1_absolute_lift_over_best_lightweight_baseline_min",
            policy_acceptance.get("kumo_point_f1_absolute_lift_over_best_lightweight_baseline_min"),
        ),
        (
            "primary_acceptance.kumo_median_detection_delay_seconds_max",
            policy_acceptance.get("kumo_median_detection_delay_seconds_max"),
        ),
        ("resource_acceptance.peak_rss_mb_max", resource_acceptance.get("peak_rss_mb_max")),
        (
            "minimum_independent_evaluation_participants",
            policy_acceptance.get("minimum_independent_evaluation_participants"),
        ),
        (
            "minimum_independent_anomaly_events",
            policy_acceptance.get("minimum_independent_anomaly_events"),
        ),
    )
    missing_policy = [name for name, value in policy_requirements if value is None]
    feature_names = [feature["name"] for feature in feature_schema.get("features", [])]
    feature_shape_compatible = (
        feature_schema.get("schema_version") == inference_config.get("feature_schema_version")
        and feature_names == report.get("input", {}).get("feature_order")
        and len(feature_names) == report.get("input", {}).get("shape", [0, 0])[1]
        and inference_config.get("checkpoint_target_dim")
        == report.get("checkpoint", {}).get("target_dim")
        and inference_config.get("checkpoint_target_dim") >= len(feature_names)
    )
    checkpoint_hash_matches = report.get("checkpoint", {}).get("sha256") == inference_config.get(
        "checkpoint_sha256"
    )
    frozen_policy_matches = comparison.get("acceptance_criteria_sha256") == policy_digest
    threshold_matches = _get(report, "evaluation_metrics", "threshold") == _get(
        comparison, "comparisons", "kumo_retrospective_batch", "threshold"
    )

    f1 = _get(report, "evaluation_metrics", "f1")
    recall = _get(report, "evaluation_metrics", "event_metrics", "event_recall")
    false_alerts = _get(report, "evaluation_metrics", "false_alerts_per_observation_hour")
    delay = _get(report, "evaluation_metrics", "event_metrics", "median_detection_delay_s")
    rss_mib = _get(report, "evaluation_inference", "peak_rss_mib")
    max_rss_mib = resource_acceptance.get("peak_rss_mb_max")
    max_event_recall = policy_acceptance.get("kumo_event_recall_min")
    max_false_alerts = policy_acceptance.get("kumo_false_alerts_per_observation_hour_max")
    min_f1_lift = policy_acceptance.get(
        "kumo_point_f1_absolute_lift_over_best_lightweight_baseline_min"
    )
    max_delay = policy_acceptance.get("kumo_median_detection_delay_seconds_max")
    resource_pass = (
        isinstance(rss_mib, int | float)
        and isinstance(max_rss_mib, int | float)
        and rss_mib <= max_rss_mib
    )
    independent = {
        "status": "NOT_RUN",
        "required_participants": policy_acceptance.get(
            "minimum_independent_evaluation_participants"
        ),
        "required_events": policy_acceptance.get("minimum_independent_anomaly_events"),
        "evidence_present": False,
    }
    engineering_failures = []
    if missing:
        engineering_failures.append("missing required evidence fields")
    if not resource_pass:
        engineering_failures.append(
            "peak RSS exceeds pre-registered resource ceiling or is missing"
        )
    if not feature_shape_compatible:
        engineering_failures.append("feature schema or checkpoint dimension mismatch")
    if not checkpoint_hash_matches:
        engineering_failures.append("checkpoint digest differs from pinned inference configuration")
    if not frozen_policy_matches:
        engineering_failures.append("comparison was not produced under the supplied frozen policy")
    if not threshold_matches:
        engineering_failures.append("diagnostic threshold differs from frozen comparison threshold")
    if missing_policy:
        engineering_failures.append(
            "pre-registered qualification policy is missing required thresholds"
        )

    baseline_rows = comparison.get("comparisons", {})
    baselines = [
        item.get("point_metrics", {}).get("f1")
        for name, item in baseline_rows.items()
        if name != "kumo_retrospective_batch"
        and isinstance(item.get("point_metrics", {}).get("f1"), int | float)
    ]
    best_baseline_f1 = max(baselines) if baselines else None
    f1_lift = (
        f1 - best_baseline_f1
        if isinstance(f1, int | float) and best_baseline_f1 is not None
        else None
    )

    return {
        "schema_version": "nasj.kumo-phase2b-qualification/1",
        "evidence": {
            "diagnostic_json_sha256": _sha256(report_path),
            "comparison_json_sha256": _sha256(comparison_path),
            "independent_policy_sha256": policy_digest,
            "feature_schema_sha256": _sha256(feature_schema_path),
            "inference_config_sha256": _sha256(inference_config_path),
            "missing_required_fields": missing,
            "missing_policy_fields": missing_policy,
            "held_out_data_tuned": report.get("data_policy", {}).get("held_out_data_tuned"),
        },
        "engineering_qualification": {
            "status": "FAIL" if engineering_failures else "PASS",
            "failures": engineering_failures,
            "feature_schema_structural_compatibility_pass": feature_shape_compatible,
            "semantic_pretrained_channel_mapping": "UNPROVEN",
            "checkpoint_hash_matches_pinned_config": checkpoint_hash_matches,
            "frozen_policy_matches_comparison": frozen_policy_matches,
            "frozen_threshold_matches_comparison": threshold_matches,
            "causal_prefix_probe_pass": _get(
                report, "causal_prefix_sdk_replay", "scores_identical_with_fixed_seed"
            )
            is True,
            "default_batch_is_noncausal": _get(
                report, "retrospective_future_perturbation", "future_context_affects_past_inputs"
            )
            is True,
            "peak_rss_mib": rss_mib,
            "peak_rss_ceiling_mib": max_rss_mib,
            "resource_budget_pass": resource_pass,
        },
        "exploratory_evaluation": {
            "status": "COMPLETE_DIAGNOSTIC" if not missing else "INCOMPLETE",
            "point_f1": f1,
            "event_recall": recall,
            "false_alerts_per_observation_hour": false_alerts,
            "median_detection_delay_s": delay,
            "best_lightweight_baseline_f1": best_baseline_f1,
            "f1_lift_over_best_baseline": f1_lift,
            "meets_proposed_performance_floors": (
                isinstance(recall, int | float)
                and max_event_recall is not None
                and recall >= max_event_recall
                and isinstance(false_alerts, int | float)
                and max_false_alerts is not None
                and false_alerts <= max_false_alerts
                and isinstance(f1_lift, int | float)
                and min_f1_lift is not None
                and f1_lift >= min_f1_lift
                and isinstance(delay, int | float)
                and max_delay is not None
                and delay <= max_delay
            ),
            "baseline_context_is_not_context_matched": True,
        },
        "independent_qualification": independent,
        "operational_approval": {"status": "NOT_APPROVED", "activation_authorized": False},
        "overall_status": "FAIL_ENGINEERING_AND_EXPLORATORY; INDEPENDENT_NOT_RUN; NOT_APPROVED",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--comparison", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--feature-schema", type=Path, required=True)
    parser.add_argument("--inference-config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = qualify(
        args.report,
        args.comparison,
        args.policy,
        args.feature_schema,
        args.inference_config,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"overall_status": result["overall_status"], "output": str(args.output)}))
    return 0 if result["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
