"""Unit tests for Phase 3F embedded export, quantization, and C++ library integration."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from nasj_ai.wellness.datasets.storage import sha256_file, write_json
from nasj_ai.wellness.tinyml.embedded_export import (
    export_headers_to_iot,
    package_embedded_release,
    render_fp32_header,
    verify_selected_parent_bundle,
)
from nasj_ai.wellness.tinyml.quantization import (
    _asymmetric_activation_params,
    _symmetric_per_channel_int8,
    forward_fp32,
    forward_int8_full,
    forward_int8_weight_only,
)


def _dummy_params() -> dict[str, object]:
    rng = np.random.default_rng(42)
    w0 = rng.normal(0.0, 0.1, size=(77, 32)).astype(np.float32)
    w1 = rng.normal(0.0, 0.1, size=(32, 16)).astype(np.float32)
    w2 = rng.normal(0.0, 0.1, size=(16, 4)).astype(np.float32)
    b0 = np.zeros(32, dtype=np.float32)
    b1 = np.zeros(16, dtype=np.float32)
    b2 = np.zeros(4, dtype=np.float32)
    wq0, ws0 = _symmetric_per_channel_int8(w0)
    wq1, ws1 = _symmetric_per_channel_int8(w1)
    wq2, ws2 = _symmetric_per_channel_int8(w2)
    return {
        "class_labels": ["manual_work_proxy", "other", "stationary_proxy", "walking"],
        "calibration_source": "synthetic",
        "calibration_split": "train",
        "calibration_samples": 16,
        "calibration_seed": 42,
        "scaler_mean": np.zeros(77, dtype=np.float32),
        "scaler_scale": np.ones(77, dtype=np.float32),
        "coefs_fp32": [w0, w1, w2],
        "intercepts_fp32": [b0, b1, b2],
        "weights_int8": [wq0, wq1, wq2],
        "weight_scales": [ws0, ws1, ws2],
        "biases_int32": [
            np.zeros(32, dtype=np.int32),
            np.zeros(16, dtype=np.int32),
            np.zeros(4, dtype=np.int32),
        ],
        "act_scales": [0.05, 0.05, 0.05],
        "act_zero_points": [0, -128, -128],
        "overflow_analysis": {"layer_0": {"int32_safe": True}},
    }


def test_quantization_symmetry_saturation_and_forward_passes() -> None:
    """Symmetric int8 weights stay in [-127, 127] and quantized forwards produce valid probs."""
    params = _dummy_params()
    for wq in params["weights_int8"]:  # type: ignore[attr-defined]
        assert wq.dtype == np.int8
        assert int(np.min(wq)) >= -127
        assert int(np.max(wq)) <= 127

    s, zp = _asymmetric_activation_params(np.array([0.0, 1.0, 2.0]), non_negative=True)
    assert s > 0.0
    assert -128 <= zp <= 127

    x = np.ones((4, 77), dtype=np.float32) * 0.25
    p_fp32 = forward_fp32(x, params)
    p_wo = forward_int8_weight_only(x, params)
    p_full = forward_int8_full(x, params)
    for p in (p_fp32, p_wo, p_full):
        assert p.shape == (4, 4)
        assert np.all(np.isfinite(p))
        assert np.allclose(np.sum(p, axis=1), 1.0, atol=1e-5)


def test_deterministic_header_export_and_immutable_release(tmp_path: Path) -> None:
    """Identical inputs produce identical headers and package_embedded_release blocks overwrite."""
    params = _dummy_params()
    parent_info = {
        "manifest": {
            "primary_run_name": "activity-mlp-compact-l2-v1",
            "artifact_version": "v0.2.0",
            "dataset_identity": "wisdm_watch_activity:v0.1.1:44bc79d8629e",
            "confidence_threshold": 0.0,
            "class_ordering": ["manual_work_proxy", "other", "stationary_proxy", "walking"],
        },
        "npz_sha256": "448694938df498a2754c23a1621cfec089fe41ef043c6776107d57948faed9c3",
    }
    h1 = render_fp32_header(parent_info=parent_info, quant_params=params)
    h2 = render_fp32_header(parent_info=parent_info, quant_params=params)
    assert h1 == h2

    hashes = export_headers_to_iot(
        parent_info=parent_info, quant_params=params, iot_models_dir=tmp_path / "models"
    )
    assert set(hashes.keys()) == {"model_fp32.hpp", "model_int8.hpp"}

    existing = tmp_path / "embedded" / "v0.1.0"
    existing.mkdir(parents=True)
    with pytest.raises(FileExistsError, match="already exists"):
        package_embedded_release(
            selected_bundle_dir=tmp_path,
            iot_models_dir=tmp_path / "models",
            quant_params=params,
            parity_report={},
            validation_report={},
            benchmark_report={},
            output_dir=tmp_path / "embedded",
            version="v0.1.0",
        )


def test_parent_bundle_verification_rejects_tamper(tmp_path: Path) -> None:
    """verify_selected_parent_bundle must reject missing files or checksum mismatches."""
    with pytest.raises(FileNotFoundError):
        verify_selected_parent_bundle(tmp_path)

    selected = Path("models/artifacts/wellness/activity/selected/v0.2.0")
    if selected.exists():
        info = verify_selected_parent_bundle(selected)
        assert info["npz_sha256"] == (
            "448694938df498a2754c23a1621cfec089fe41ef043c6776107d57948faed9c3"
        )

    # Check tamper detection on minimal synthetic bundle
    bdir = tmp_path / "b"
    bdir.mkdir()
    for fn in (
        "scaler_parameters.json",
        "feature_schema.json",
        "label_mapping.json",
        "inference_config.json",
        "model_selection.json",
        "golden_fixtures.json",
    ):
        (bdir / fn).write_text("{}", encoding="utf-8")
    np.savez(bdir / "network_parameters.npz", coef_0=np.zeros((77, 32)))
    write_json(
        {"file_checksums": {"network_parameters.npz": "0" * 64}},
        bdir / "manifest.json",
    )
    with pytest.raises(ValueError, match="Checksum mismatch"):
        verify_selected_parent_bundle(bdir)


def test_embedded_release_v010_and_iot_cpp_if_present() -> None:
    """Verify packaged embedded/v0.1.0 checksums and C++ test binary if present."""
    emb = Path("models/artifacts/wellness/activity/embedded/v0.1.0")
    if emb.exists():
        exp = json.loads((emb / "export_manifest.json").read_text(encoding="utf-8"))
        for fname, expected in exp["file_checksums"].items():
            assert sha256_file(emb / fname) == expected

    cpp_test = Path("../iot/embedded/build/test_embedded")
    if cpp_test.exists():
        res = subprocess.run([str(cpp_test)], capture_output=True, text=True, check=True)
        assert "All C++ embedded tests passed" in res.stdout
