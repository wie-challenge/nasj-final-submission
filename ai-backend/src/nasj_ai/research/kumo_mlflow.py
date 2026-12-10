"""Reconcile historical Kumo records into the private NASJ MLflow service."""

import argparse
import fcntl
import json
import os
import sys
import tempfile
from collections import defaultdict
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from mlflow.entities import Metric, Param
from mlflow.exceptions import MlflowException

from nasj_ai.mlops.tracking import ActiveRunContext, ExperimentTracker

from .archive import Rejected, require
from .kumo_history import RECEIPT_ID, RECEIPT_SHA, Evidence, build_plan, digest, finite
from .kumo_package import ARCHIVE, FROZEN
from .kumo_store import DEFAULT_STORAGE, encode, private, storage_path

EXPERIMENT = "nasj/wellness/physiological-anomaly-detection"
PREFIX = "nasj.kumo_history."
TRACKING_URI = "http://127.0.0.1:5000"
ARTIFACT = "historical_record.json"
STATE = PREFIX + "state"
BATCH_STATE = PREFIX + "batch_state"
SOURCE = PREFIX + "source_identity"
DEFAULT_PACKAGE = DEFAULT_STORAGE / FROZEN.hashes[ARCHIVE]


def loopback(uri: str) -> None:
    parsed = urlsplit(uri)
    require(
        parsed.scheme == "http"
        and parsed.hostname in ("127.0.0.1", "::1", "localhost")
        and parsed.netloc
        in (f"{parsed.hostname}:{parsed.port}", f"[{parsed.hostname}]:{parsed.port}")
        and parsed.port
        and parsed.path in ("", "/")
        and not parsed.query
        and not parsed.fragment,
        "Tracking URI must be an explicit loopback HTTP endpoint",
        "SECURITY_REJECTION",
    )
    # Prevent HTTP proxy settings from routing a local tracking call to another service.
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "*"
    os.environ["MLFLOW_HTTP_REQUEST_MAX_RETRIES"] = "0"


def experiment_tags(plan: list[dict[str, Any]]) -> dict[str, str]:
    return {
        PREFIX + "batch_identity": digest(encode({"records": plan})),
        PREFIX + "receipt_identity": RECEIPT_ID,
        PREFIX + "receipt_sha256": RECEIPT_SHA,
        PREFIX + "archive_sha256": plan[0]["provenance"]["archive_sha256"],
        "nasj.model_domain": "physiological_anomaly_research",
        "nasj.stage": "historical_import",
        "nasj.origin": "kaggle",
        "research_only": "true",
        "production_approved": "false",
        "clinical_validation_complete": "false",
        "public_redistribution_approved": "false",
    }


def run_tags(item: dict[str, Any]) -> dict[str, str]:
    common = item["provenance"]
    return {
        SOURCE: item["source_identity"],
        PREFIX + "record_key": item["historical_record"],
        PREFIX + "payload_sha256": digest(encode(item)),
        "nasj.stage": "historical_import",
        "nasj.origin": "kaggle",
        "nasj.historical_group": item["group"],
        "nasj.original_id": item["original_id"],
        "nasj.archive_sha256": common["archive_sha256"],
        "nasj.receipt_identity": common["receipt_identity"],
        "nasj.checkpoint_sha256": common["canonical_checkpoint_sha256"],
        "nasj.thresholds_sha256": common["frozen_thresholds_sha256"],
        "research_only": "true",
        "production_approved": "false",
        "clinical_validation_complete": "false",
        "public_redistribution_approved": "false",
    }


def expected_metrics(item: dict[str, Any]) -> dict[str, dict[int, float]]:
    metrics: dict[str, dict[int, float]] = defaultdict(dict)
    for key, step, value in item["metrics"]:
        require(step not in metrics[key], "Duplicate planned metric point")
        metrics[key][step] = finite(value)
    return dict(metrics)


class HistoricalTracker:
    def __init__(self, tracker: ExperimentTracker) -> None:
        self.tracker = tracker
        self.client = tracker.client

    def experiment(self, plan: list[dict[str, Any]], *, create: bool) -> Any:
        tags = experiment_tags(plan)
        experiment = self.client.get_experiment_by_name(EXPERIMENT)
        if experiment is None:
            if not create:
                return None
            exp_id = self.client.create_experiment(
                EXPERIMENT, tags={**tags, BATCH_STATE: "partial"}
            )
            experiment = self.client.get_experiment(exp_id)
        require(
            experiment.lifecycle_stage == "active"
            and experiment.artifact_location == f"mlflow-artifacts:/{experiment.experiment_id}",
            "Unexpected experiment lifecycle or artifact destination",
        )
        require(
            all(experiment.tags.get(k) == v for k, v in tags.items())
            and experiment.tags.get(BATCH_STATE) in {"partial", "complete"},
            "Existing experiment metadata conflicts with planned batch",
        )
        return experiment

    def existing(self, exp_id: str, plan: list[dict[str, Any]]) -> dict[str, Any]:
        expected = {item["source_identity"]: item for item in plan}
        found = {}
        token = None
        while True:
            page = self.client.search_runs(
                [exp_id], run_view_type=3, max_results=1000, page_token=token
            )
            for run in page:
                identity = run.data.tags.get(SOURCE)
                require(
                    identity in expected
                    and identity not in found
                    and run.info.lifecycle_stage == "active",
                    "Unknown, duplicate, or deleted run in historical experiment",
                )
                item = expected[identity]
                require(
                    all(run.data.tags.get(k) == v for k, v in run_tags(item).items()),
                    "Run identity or source evidence conflict",
                )
                require(
                    run.data.tags.get(STATE) in {"pending", "complete"}
                    and run.info.run_name == item["historical_record"]
                    and run.info.artifact_uri
                    == f"mlflow-artifacts:/{exp_id}/{run.info.run_id}/artifacts",
                    "Unexpected run state or artifact destination",
                )
                found[item["source_identity"]] = run
            token = page.token
            if not token:
                return found

    def reconcile(self, run: Any, item: dict[str, Any], *, write: bool) -> None:
        run_id = run.info.run_id
        complete = run.data.tags[STATE] == "complete"
        can_write = write and not complete
        params = item["parameters"]
        require(
            all(params.get(k) == v for k, v in run.data.params.items()), "Conflicting run parameter"
        )
        planned = expected_metrics(item)
        require(run.data.metrics.keys() <= planned.keys(), "Unexpected historical metric")
        missing = []
        for key, steps in planned.items():
            observed = {}
            if key in run.data.metrics:
                for metric in self.client.get_metric_history(run_id, key):
                    require(
                        metric.step not in observed and steps.get(metric.step) == metric.value,
                        "Conflicting or duplicate historical metric point",
                    )
                    observed[metric.step] = metric.value
            for step, value in steps.items():
                if step not in observed:
                    missing.append(Metric(key, value, run.info.start_time, step))
        pending_params = [Param(k, v) for k, v in params.items() if k not in run.data.params]
        artifacts = self.client.list_artifacts(run_id)
        have_artifact = bool(artifacts)
        if have_artifact:
            require(
                len(artifacts) == 1
                and artifacts[0].path == ARTIFACT
                and not artifacts[0].is_dir
                and artifacts[0].file_size == len(encode(item)),
                "Unexpected historical artifact",
            )
            with tempfile.TemporaryDirectory() as directory:
                local = self.tracker.download_artifact(run_id, ARTIFACT, Path(directory))
                require(
                    local.read_bytes() == encode(item), "Conflicting historical artifact content"
                )
        if not can_write:
            require(
                not missing
                and not pending_params
                and have_artifact
                and complete
                and run.info.status == "FINISHED",
                "Incomplete historical record",
            )
            return
        # Only missing values are written. Any conflicting observation stops reconciliation.
        for offset in range(0, len(missing), 500):
            self.client.log_batch(run_id, metrics=missing[offset : offset + 500])
        if pending_params:
            self.client.log_batch(run_id, params=pending_params)
        if not have_artifact:
            ActiveRunContext(self.client, run_id, run.info.experiment_id).log_dict_artifact(
                item, ARTIFACT
            )
        self.client.set_terminated(run_id, status="FINISHED")
        self.client.set_tag(run_id, STATE, "complete")

    def execute(self, plan: list[dict[str, Any]], operation: str) -> dict[str, Any]:
        write = operation == "import"
        experiment = self.experiment(plan, create=write)
        batch = experiment_tags(plan)[PREFIX + "batch_identity"]
        result: dict[str, Any] = {"experiment": EXPERIMENT, "batch_identity": batch, "runs": {}}
        if experiment is None:
            return {**result, "status": "PLANNED" if operation == "plan" else "NOT_IMPORTED"}
        exp_id = experiment.experiment_id
        result["experiment_id"] = exp_id
        found = self.existing(exp_id, plan)
        result["runs"] = {r.data.tags[PREFIX + "record_key"]: r.info.run_id for r in found.values()}
        complete = experiment.tags[BATCH_STATE] == "complete"
        if operation in {"plan", "status"}:
            return {
                **result,
                "status": "PLANNED"
                if operation == "plan"
                else ("COMPLETE" if complete else "PARTIAL"),
            }
        if complete:
            require(len(found) == len(plan), "Complete batch has missing runs")
        require(write or complete, "Historical batch is incomplete")
        for item in plan:
            run = found.get(item["source_identity"])
            if run is None:
                require(write and not complete, "Missing historical run")
                run = self.client.create_run(
                    exp_id,
                    run_name=item["historical_record"],
                    tags={**run_tags(item), STATE: "pending"},
                )
            self.reconcile(run, item, write=write and not complete)
            result["runs"][item["historical_record"]] = run.info.run_id
        if write and not complete:
            self.client.set_experiment_tag(exp_id, BATCH_STATE, "complete")
        return {
            **result,
            "status": ("ALREADY_IMPORTED" if complete else "IMPORTED") if write else "VERIFIED",
        }


def import_locked(tracker: HistoricalTracker, plan: list[dict[str, Any]]) -> dict[str, Any]:
    root = storage_path(DEFAULT_STORAGE.parent / "history-locks", create=True)
    lock = root / "physiological-mlflow.lock"
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "r+b") as handle:
        private(lock, directory=False)
        fcntl.flock(handle, fcntl.LOCK_EX)
        return tracker.execute(plan, "import")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("plan", "import", "verify", "status"))
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--tracking-uri", default=TRACKING_URI)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.dry_run and args.operation not in {"import", "plan"}:
        parser.error("--dry-run is available for import and plan")
    operation = "plan" if args.dry_run else args.operation
    try:
        loopback(args.tracking_uri)
        plan = build_plan(Evidence(args.package.expanduser()))
        # MLflow emits run URLs to stdout on termination. Keep CLI JSON parseable.
        with redirect_stdout(sys.stderr):
            tracker = HistoricalTracker(ExperimentTracker(args.tracking_uri))
            result = (
                import_locked(tracker, plan)
                if operation == "import"
                else tracker.execute(plan, operation)
            )
        result["inventory"] = {
            item["historical_record"]: {
                "metric_points": len(item["metrics"]),
                "parameters": len(item["parameters"]),
                "source_identity": item["source_identity"],
            }
            for item in plan
        }
    except Rejected as exc:
        print(json.dumps({"status": exc.code, "error": str(exc)}), file=sys.stderr)
        return 4 if exc.code == "SECURITY_REJECTION" else 3
    except (KeyError, TypeError, ValueError, UnicodeError):
        print(
            json.dumps({"status": "INVALID_INPUT", "error": "Invalid source schema or URI"}),
            file=sys.stderr,
        )
        return 3
    except (OSError, MlflowException):
        print(
            json.dumps(
                {
                    "status": "IO_OR_TRACKING_FAILURE",
                    "error": "Source or loopback tracking operation failed. "
                    "Existing records are preserved.",
                }
            ),
            file=sys.stderr,
        )
        return 5
    print(json.dumps(result, indent=None if args.json else 2, sort_keys=True))
    return 6 if result["status"] == "NOT_IMPORTED" else 0


if __name__ == "__main__":
    sys.exit(main())
