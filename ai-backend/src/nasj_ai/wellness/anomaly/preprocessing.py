"""Causal preprocessing and reference-only normalization for physiological sequences."""

from __future__ import annotations

from typing import Any

import numpy as np
from pydantic import Field

from nasj_ai.schemas.common import StrictModel
from nasj_ai.wellness.anomaly.data import LoadedPhysiologicalSplit, PhysiologicalSequence
from nasj_ai.wellness.anomaly.quality import SequenceQualityReport, assess_sequence_quality


class ReferenceNormalizationParams(StrictModel):
    """Global robust & standard normalization parameters fitted strictly on reference split."""

    feature_names: list[str]
    median: list[float]
    iqr_scale: list[float]
    mean: list[float]
    std: list[float]
    covariance_inv: list[list[float]] = Field(default_factory=list)
    reference_dataset_identity: str
    reference_num_valid_rows: int = Field(ge=1)


def fit_reference_normalization(
    ref_split: LoadedPhysiologicalSplit,
    *,
    flatline_window_s: int = 15,
    flatline_eps: float = 1e-6,
    cov_reg: float = 1e-3,
) -> ReferenceNormalizationParams:
    """Fit global scale parameters and regularized covariance exclusively on reference split."""
    valid_rows_list: list[np.ndarray] = []
    for seq in ref_split.sequences:
        qr = assess_sequence_quality(
            seq, flatline_window_s=flatline_window_s, flatline_eps=flatline_eps
        )
        both_valid = np.all(qr.channel_valid, axis=1)
        if np.any(both_valid):
            valid_rows_list.append(seq.features[both_valid])

    if not valid_rows_list:
        raise ValueError("No valid rows found in reference split for normalization")

    mat = np.vstack(valid_rows_list)
    med = np.median(mat, axis=0)
    q75, q25 = np.percentile(mat, [75, 25], axis=0)
    iqr = np.where((q75 - q25) > 1e-6, (q75 - q25) / 1.349, 1.0)
    mean = np.mean(mat, axis=0)
    std = np.std(mat, axis=0)
    std_safe = np.where(std > 1e-6, std, 1.0)

    z = (mat - mean[None, :]) / std_safe[None, :]
    cov = np.cov(z, rowvar=False) + cov_reg * np.eye(mat.shape[1], dtype=np.float64)
    cov_inv = np.linalg.inv(cov)

    return ReferenceNormalizationParams(
        feature_names=list(ref_split.feature_names),
        median=[round(float(x), 8) for x in med],
        iqr_scale=[round(float(x), 8) for x in iqr],
        mean=[round(float(x), 8) for x in mean],
        std=[round(float(x), 8) for x in std_safe],
        covariance_inv=[[round(float(v), 8) for v in row] for row in cov_inv],
        reference_dataset_identity=ref_split.lineage.dataset_identity,
        reference_num_valid_rows=int(len(mat)),
    )


def causal_scale_sequence(
    seq: PhysiologicalSequence,
    norm_params: ReferenceNormalizationParams,
    quality: SequenceQualityReport,
    *,
    mode: str = "standard",
) -> dict[str, Any]:
    """Scale a sequence causally point-by-point using reference-only parameters."""
    loc = np.asarray(norm_params.median if mode == "robust" else norm_params.mean, dtype=np.float64)
    scl = np.asarray(
        norm_params.iqr_scale if mode == "robust" else norm_params.std, dtype=np.float64
    )
    scaled = np.full_like(seq.features, np.nan, dtype=np.float64)
    for t in range(len(seq.features)):
        for c in range(seq.features.shape[1]):
            if quality.channel_valid[t, c]:
                scaled[t, c] = (seq.features[t, c] - loc[c]) / scl[c]
    return {"scaled_features": scaled, "loc": loc, "scale": scl}
