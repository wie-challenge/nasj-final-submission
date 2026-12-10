"""Unit tests for Phase 3E comparative selection, final test gating, and packaging."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from nasj_ai.wellness.contracts.manifest import DatasetManifest
from nasj_ai.wellness.datasets.storage import sha256_file, verify_release, write_json
from nasj_ai.wellness.tinyml.data import load_activity_split
from nasj_ai.wellness.tinyml.evaluation import DEVELOPMENT_LABELS
from nasj_ai.wellness.tinyml.features import extract_window_features, feature_names
from nasj_ai.wellness.tinyml.final_eval import (
    compute_participant_bootstrap_ci,
    package_selected_model_bundle,
    register_evaluated_candidate,
    run_final_test_evaluation,
)
from nasj_ai.wellness.tinyml.mlp import (
    MLPCandidateConfig,
    apply_standardizer,
    fit_standardizer,
    numpy_mlp_forward,
    train_mlp,
    verify_portable_parity,
)
from nasj_ai.wellness.tinyml.random_forest import (
    evaluate_common_motion_projection,
    evaluate_confidence_rejection,
)
from nasj_ai.wellness.tinyml.selection import (
    analyze_reminder_implications,
    verify_selection_record,
)


def test_final_test_access_blocked_without_authorization(tmp_path: Path) -> None:
    """Ordinary loading and final evaluation must block test split without allow_test=True."""
    with pytest.raises(PermissionError, match="blocked"):
        load_activity_split(tmp_path, "test", allow_test=False)

    with pytest.raises(PermissionError, match="allow_test=True"):
        run_final_test_evaluation(
            selection_record_path=tmp_path / "missing.json",
            validation_report_path=tmp_path / "val.json",
            dataset_dir=tmp_path,
            allow_test=False,
        )


def test_selection_record_tamper_and_missing_detection(tmp_path: Path) -> None:
    """verify_selection_record must fail on missing file or tampered candidate checksum."""
    with pytest.raises(FileNotFoundError):
        verify_selection_record(tmp_path / "nonexistent.json")

    dummy_file = tmp_path / "bundle" / "model.joblib"
    dummy_file.parent.mkdir(parents=True)
    dummy_file.write_bytes(b"original-bytes")
    scaler_file = tmp_path / "bundle" / "scaler_parameters.json"
    scaler_file.write_text('{"mean":[0],"scale":[1]}', encoding="utf-8")

    rec_path = tmp_path / "model_selection.json"
    record = {
        "schema_version": "1.0.0",
        "policy_version": "2.0.0-application-oriented",
        "created_at": "2026-12-01T00:00:00Z",
        "policy_revision_note": "test",
        "primary_candidate_id": "cand_d",
        "primary_run_name": "activity-mlp-compact-l2-v1",
        "selection_rationale": "test",
        "reference_candidates": [
            {
                "candidate_id": "cand_d",
                "role": "primary",
                "run_name": "activity-mlp-compact-l2-v1",
                "model_family": "mlp",
                "original_mlflow_run_id": "orig",
                "artifact_mlflow_run_id": "repro",
                "artifact_source": "reproduced_exact_config",
                "artifact_dir": str(dummy_file.parent),
                "file_checksums": {"model.joblib": sha256_file(dummy_file)},
            }
        ],
        "deterministic_fallback": {"name": "combined_005g_gyro10"},
        "dataset_identity": "wisdm_watch_activity:v0.1.1:44bc79d8629e",
        "dataset_name": "wisdm_watch_activity",
        "dataset_version": "v0.1.1",
        "dataset_manifest_checksum": "a" * 64,
        "feature_schema_version": "1.0.0",
        "feature_count": 77,
        "feature_names": feature_names(include_temporal=True),
        "channel_order": [
            "accel_x_g",
            "accel_y_g",
            "accel_z_g",
            "gyro_x_dps",
            "gyro_y_dps",
            "gyro_z_dps",
        ],
        "scaler_parameters_checksum": sha256_file(scaler_file),
        "class_ordering": list(DEVELOPMENT_LABELS),
        "confidence_policy": {
            "threshold": 0.0,
            "policy_mode": "no_rejection_reference",
            "rationale": "test",
        },
        "metric_definitions": {"macro_f1": "mean"},
        "acceptance_criteria": {"min_test_macro_f1": 0.65},
        "failure_criteria": {"max_validation_to_test_macro_f1_drop": 0.15},
        "git_commit_sha": "abc123",
        "git_dirty": False,
        "dependency_versions": {"numpy": "2.5.5"},
    }
    write_json(record, rec_path)
    verified = verify_selection_record(rec_path)
    assert verified.primary_candidate_id == "cand_d"

    # Tamper model file
    dummy_file.write_bytes(b"tampered-bytes")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        verify_selection_record(rec_path)


def test_full_denominator_vs_accepted_only_and_confidence_rejection() -> None:
    """Abstentions ('other'/'unknown'/rejected) must remain in full-denominator recall."""
    y_true = ["manual_work_proxy", "manual_work_proxy", "stationary_proxy", "other"]
    y_pred = ["manual_work_proxy", "other", "stationary_proxy", "other"]

    proj = evaluate_common_motion_projection(y_true, y_pred)
    # 1 of 2 active_motion windows hit, 1 abstained ('other') -> 0.5 full, 1.0 accepted
    assert proj["active_motion_recall_full"] == 0.5
    assert proj["active_motion_recall_accepted"] == 1.0
    assert proj["manual_work_abstention_rate"] == 0.5
    assert proj["other_class_total"] == 1

    probs = np.array(
        [
            [0.9, 0.1, 0.0, 0.0],
            [0.4, 0.3, 0.2, 0.1],
            [0.0, 0.1, 0.8, 0.1],
            [0.1, 0.7, 0.1, 0.1],
        ],
        dtype=np.float64,
    )
    curve = evaluate_confidence_rejection(probs, list(DEVELOPMENT_LABELS), y_true, [0.0, 0.5])
    assert curve[0]["coverage"] == 1.0
    assert curve[1]["coverage"] == 0.75
    assert curve[1]["rejection_rate"] == 0.25


def test_participant_bootstrap_ci_and_reminder_implications() -> None:
    """Grouped participant bootstrap and within-segment reminder analysis work deterministically."""
    y_true = ["walking", "manual_work_proxy", "stationary_proxy", "other"] * 4
    y_pred = ["walking", "stationary_proxy", "stationary_proxy", "other"] * 4
    pids = ["p1"] * 4 + ["p2"] * 4 + ["p3"] * 4 + ["p4"] * 4
    wids = [f"{p}_seg_A_00_w{i:05d}" for p, i in zip(pids, range(len(pids)), strict=True)]
    orig = ["walking", "typing", "sitting", "pasta"] * 4

    ci = compute_participant_bootstrap_ci(y_true, y_pred, pids, n_boot=50, seed=42)
    assert ci["num_participants"] == 4
    assert len(ci["macro_f1_ci95"]) == 2
    assert ci["macro_f1_ci95"][0] <= ci["macro_f1_ci95"][1]

    rem = analyze_reminder_implications(
        window_ids=wids,
        participant_ids=pids,
        y_true_dev=y_true,
        y_true_orig=orig,
        y_pred_dev=y_pred,
    )
    assert rem["num_homogeneous_segments"] == 4
    assert rem["max_consecutive_manual_task_failures"] == 1
    assert rem["max_consecutive_manual_false_low_motion"] == 1


def test_portable_mlp_parity_zero_variance_and_nonfinite_rejection() -> None:
    """Portable NumPy forward pass matches sklearn and rejects nonfinite inputs."""
    rng = np.random.default_rng(42)
    wins = rng.normal(0.0, 0.5, size=(32, 40, 6))
    X_raw = np.vstack(
        [
            extract_window_features(w, sampling_frequency_hz=20.0, include_temporal=True)
            for w in wins
        ]
    )
    y = [DEVELOPMENT_LABELS[i % 4] for i in range(32)]
    mean, scale = fit_standardizer(X_raw)
    X_scaled = apply_standardizer(X_raw, mean, scale)

    cand = MLPCandidateConfig(
        run_name="test-mlp",
        hidden_layer_sizes=[8],
        max_iter=20,
        batch_size=16,
        use_sample_weight=False,
    )
    clf, _ = train_mlp(X_scaled, y, cand, seed=42)
    parity = verify_portable_parity(clf, X_raw, mean=mean, scale=scale)
    assert parity["passed"] is True

    with pytest.raises(ValueError, match="nonfinite"):
        numpy_mlp_forward(
            np.full((1, X_raw.shape[1]), np.nan),
            mean=mean,
            scale=scale,
            coefs=[np.asarray(w, dtype=np.float64) for w in clf.coefs_],
            intercepts=[np.asarray(b, dtype=np.float64) for b in clf.intercepts_],
        )


def test_registry_blocks_production_alias_and_immutable_release(tmp_path: Path) -> None:
    """Registry helper must reject approved/production aliases and verify_release checks JSON."""
    with pytest.raises(ValueError, match="Forbidden production/approval alias"):
        register_evaluated_candidate(selected_bundle_dir=tmp_path, alias="production")
    with pytest.raises(ValueError, match="Forbidden production/approval alias"):
        register_evaluated_candidate(selected_bundle_dir=tmp_path, alias="approved")

    existing = tmp_path / "selected" / "v0.2.0"
    existing.mkdir(parents=True)
    with pytest.raises(FileExistsError, match="already exists"):
        package_selected_model_bundle(
            selection_record_path=tmp_path / "s.json",
            validation_report_path=tmp_path / "v.json",
            test_report_path=tmp_path / "t.json",
            golden_fixtures_path=tmp_path / "g.json",
            output_dir=tmp_path / "selected",
            version="v0.2.0",
        )


def test_wisdm_v011_metadata_integrity_if_present() -> None:
    """Verify wisdm/v0.1.1 includes all JSON metadata checksums if present locally."""
    v011 = Path("data/processed/wellness/activity/wisdm/v0.1.1")
    if not v011.exists():
        pytest.skip("wisdm/v0.1.1 not present locally")
    manifest: DatasetManifest = verify_release(v011)
    for fname in (
        "train.parquet",
        "validation.parquet",
        "test.parquet",
        "label_mapping.json",
        "participant_splits.json",
        "preprocessing_config.json",
        "quality_report.json",
    ):
        assert fname in manifest.file_checksums
