"""Probe a restored MLflow server through its API. Runs INSIDE the restored container.

It is mounted read-only into the restored MLflow container by ``restore_verify.sh`` and uses the
MLflow client that is already installed in the image, talking to the server on 127.0.0.1:5000
inside the container (the host port is not used, so the ``--allowed-hosts`` setting applies).

Output (stdout, JSON): counts seen through the API, alias resolution results and SHA-256 of
artifacts downloaded through the artifact proxy. ``nasj_ai.mlops.restore_check`` compares this
with the backup.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

from mlflow.entities import ViewType
from mlflow.tracking import MlflowClient

MAX_RUNS = int(os.environ.get("PROBE_MAX_RUNS", "25"))
MAX_BYTES = int(os.environ.get("PROBE_MAX_BYTES", str(200 * 1024 * 1024)))


def _all_artifact_paths(client: MlflowClient, run_id: str, path: str | None = None) -> list[str]:
    files: list[str] = []
    for info in client.list_artifacts(run_id, path):
        if info.is_dir:
            files.extend(_all_artifact_paths(client, run_id, info.path))
        else:
            files.append(info.path)
    return files


def main() -> int:
    client = MlflowClient(tracking_uri="http://127.0.0.1:5000")
    experiments = client.search_experiments(view_type=ViewType.ALL)
    runs = []
    for experiment in experiments:
        runs.extend(client.search_runs([experiment.experiment_id], max_results=1000))

    models = client.search_registered_models(max_results=1000)
    versions = client.search_model_versions(max_results=10000)
    aliases = 0
    alias_failures: list[str] = []
    for model in models:
        for alias, version in (model.aliases or {}).items():
            aliases += 1
            try:
                resolved = client.get_model_version_by_alias(model.name, alias)
                if str(resolved.version) != str(version):
                    alias_failures.append(f"{model.name}@{alias}")
            except Exception:  # noqa: BLE001 - report, never crash the probe
                alias_failures.append(f"{model.name}@{alias}")

    downloads: list[dict[str, object]] = []
    budget = MAX_BYTES
    with tempfile.TemporaryDirectory() as tmp:
        for run in runs[:MAX_RUNS]:
            prefix = run.info.artifact_uri.removeprefix("mlflow-artifacts:/").strip("/")
            for rel in _all_artifact_paths(client, run.info.run_id):
                if budget <= 0:
                    break
                local = Path(client.download_artifacts(run.info.run_id, rel, tmp))
                data = local.read_bytes()
                budget -= len(data)
                downloads.append(
                    {"store_path": f"{prefix}/{rel}", "sha256": hashlib.sha256(data).hexdigest()}
                )

    print(
        json.dumps(
            {
                "counts": {
                    "experiments": len(experiments),
                    "runs": len(runs),
                    "registered_models": len(models),
                    "model_versions": len(versions),
                    "aliases": aliases,
                },
                "alias_resolution_failures": alias_failures,
                "artifact_downloads": downloads,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
