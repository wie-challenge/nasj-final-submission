"""Reusable MLflow experiment-tracking wrapper with explicit failure handling."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import mlflow
from mlflow.tracking import MlflowClient

from nasj_ai.mlops.config import TrackingConfig, is_secret_key, tracking_config_sha256
from nasj_ai.mlops.lineage import DatasetLineageRecord, collect_reproducibility_metadata


class TrackingError(RuntimeError):
    """Raised when an MLflow tracking operation fails."""


class ActiveRunContext:
    """Handle for logging parameters, metrics, tags, and artifacts to an active run."""

    def __init__(self, client: MlflowClient, run_id: str, experiment_id: str) -> None:
        self._client = client
        self.run_id = run_id
        self.experiment_id = experiment_id

    def log_params(self, params: dict[str, Any]) -> None:
        for key, value in params.items():
            if is_secret_key(key):
                raise ValueError(f"Refusing to log potential secret parameter: {key}")
            self._client.log_param(self.run_id, key, str(value)[:500])

    def log_metrics(self, metrics: dict[str, float], step: int | None = None) -> None:
        for key, value in metrics.items():
            self._client.log_metric(self.run_id, key, float(value), step=step or 0)

    def log_tags(self, tags: dict[str, str]) -> None:
        for key, value in tags.items():
            if is_secret_key(key):
                raise ValueError(f"Refusing to log potential secret tag: {key}")
            self._client.set_tag(self.run_id, key, str(value)[:5000])

    def log_dict_artifact(self, payload: Any, artifact_file: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / Path(artifact_file).name
            target.write_text(
                json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            parent = str(Path(artifact_file).parent)
            artifact_path = None if parent == "." else parent
            self._client.log_artifact(self.run_id, str(target), artifact_path=artifact_path)

    def log_file_artifact(self, local_path: Path, artifact_path: str | None = None) -> None:
        self._client.log_artifact(self.run_id, str(local_path), artifact_path=artifact_path)


class ExperimentTracker:
    """Context-managed MLflow client wrapper without global initialization on import."""

    def __init__(self, tracking_uri: str) -> None:
        self.tracking_uri = tracking_uri
        self.client = MlflowClient(tracking_uri=tracking_uri)

    def ensure_experiment(self, name: str) -> str:
        """Idempotently create or retrieve an MLflow experiment ID."""
        try:
            existing = self.client.get_experiment_by_name(name)
            if existing is not None:
                return str(existing.experiment_id)
            return str(self.client.create_experiment(name))
        except Exception as exc:
            raise TrackingError(
                f"Failed to ensure experiment '{name}' at {self.tracking_uri}: {exc}"
            ) from exc

    @contextmanager
    def start_run(
        self,
        config: TrackingConfig,
        *,
        lineage: list[DatasetLineageRecord] | None = None,
        stage: str = "development",
    ) -> Iterator[ActiveRunContext]:
        """Start a tracked MLflow run, logging reproducibility and lineage metadata."""
        mlflow.set_tracking_uri(self.tracking_uri)
        exp_id = self.ensure_experiment(config.experiment_name)
        started_at = datetime.now(tz=UTC).isoformat()

        try:
            run = self.client.create_run(
                experiment_id=exp_id,
                run_name=config.run_name,
                tags={
                    "nasj.model_domain": config.model_domain,
                    "nasj.environment": config.environment,
                    "nasj.purpose": config.purpose,
                    "nasj.stage": stage,
                    "nasj.started_at": started_at,
                },
            )
        except Exception as exc:
            raise TrackingError(f"Failed to create run at {self.tracking_uri}: {exc}") from exc

        ctx = ActiveRunContext(self.client, run.info.run_id, exp_id)
        try:
            cfg_sha = tracking_config_sha256(config)
            repro = collect_reproducibility_metadata(
                config_checksum=cfg_sha,
                seed=config.seed,
                stage=stage,
            )
            ctx.log_params(
                {
                    "seed": config.seed,
                    "environment": config.environment,
                    "model_domain": config.model_domain,
                    "config_checksum": cfg_sha,
                }
            )
            ctx.log_tags(
                {
                    "repro.git_commit_sha": str(repro["git_commit_sha"]),
                    "repro.git_dirty": str(repro["git_dirty"]),
                    "repro.eligible_for_approval": str(repro["eligible_for_approval"]),
                    "repro.python_version": str(repro["python_version"]),
                    "repro.uv_lock_sha256": str(repro["uv_lock_sha256"]),
                }
            )
            if config.artifact_policy.log_configs:
                ctx.log_dict_artifact(config.model_dump(mode="json"), "config/tracking_config.json")
                ctx.log_dict_artifact(repro, "reproducibility/metadata.json")
            if lineage:
                ctx.log_tags(
                    {
                        "dataset.identities": ",".join(item.dataset_identity for item in lineage),
                    }
                )
                ctx.log_dict_artifact(
                    [item.model_dump(mode="json") for item in lineage],
                    "lineage/datasets.json",
                )

            yield ctx
            ctx.log_tags({"nasj.ended_at": datetime.now(tz=UTC).isoformat()})
            self.client.set_terminated(ctx.run_id, status="FINISHED")
        except Exception:
            try:
                ctx.log_tags({"nasj.ended_at": datetime.now(tz=UTC).isoformat()})
                self.client.set_terminated(ctx.run_id, status="FAILED")
            except Exception:
                pass
            raise

    def get_run(self, run_id: str) -> Any:
        return self.client.get_run(run_id)

    def download_artifact(self, run_id: str, artifact_path: str, dst_dir: Path) -> Path:
        dst_dir.mkdir(parents=True, exist_ok=True)
        local = self.client.download_artifacts(run_id, artifact_path, str(dst_dir))
        return Path(local)
