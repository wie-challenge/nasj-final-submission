from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from mlflow.exceptions import MlflowException

from nasj_ai.mlops.tracking import ActiveRunContext
from nasj_ai.research import kumo_history as history
from nasj_ai.research import kumo_mlflow as importer
from nasj_ai.research.archive import Rejected
from nasj_ai.research.kumo_store import encode


def item() -> dict[str, Any]:
    record = history.Record("method", "method_comparison", "original")
    record.metric("internal/synthetic/point_f1", "0.125")
    record.metric("external/synthetic/point_f1", "0.25")
    record.params["seed"] = "42"
    result = record.payload(
        {},
        {
            "archive_sha256": "f" * 64,
            "receipt_identity": "a" * 64,
            "canonical_checkpoint_sha256": "b" * 64,
            "frozen_thresholds_sha256": "c" * 64,
        },
    )
    result["source_identity"] = history.digest(encode(result))
    return result


def setup_tracker() -> tuple[Mock, importer.HistoricalTracker]:
    tracker = Mock()
    tracker.client.get_experiment_by_name.return_value = None
    return tracker, importer.HistoricalTracker(tracker)


@pytest.mark.parametrize("value", ["", "NaN", "Infinity", "1e999", "participant-023"])
def test_invalid_metrics(value: str) -> None:
    with pytest.raises(Rejected):
        history.finite(value)


def test_deterministic_planning_and_protocol_boundaries() -> None:
    assert item() == item()
    record = history.Record("method", "method_comparison", "original")
    record.metric("internal/synthetic/point_f1", "0.1")
    with pytest.raises(Rejected, match="Ambiguous"):
        record.metric("internal/synthetic/point_f1", "0.2")
    record.metric("external/synthetic/point_f1", "0.2")
    with pytest.raises(Rejected, match="Missing"):
        record.attach("external/natural", {}, "flag_fraction_scheduled")
    assert len(record.metrics) == 2


def test_source_digest_and_privacy_projection() -> None:
    evidence = object.__new__(history.Evidence)
    evidence.index = {"trusted": "0" * 64}
    evidence._read = Mock(return_value=b"changed evidence")  # type: ignore[method-assign]
    with pytest.raises(Rejected, match="digest"):
        evidence.data("trusted")
    record = history.Record("method", "group", "source")
    record.attach(
        "internal/synthetic", {"point_f1": "0.5", "participant": "secret", "hr": "72"}, "point_f1"
    )
    payload = encode(record.payload({}, {}))
    assert b"secret" not in payload and b'"72"' not in payload


@pytest.mark.parametrize(
    "uri",
    ["https://example.com:5000", "http://localhost:5000/x", "http://127.0.0.1:5000@192.0.2.1:5000"],
)
def test_excludes_external_tracking(uri: str) -> None:
    with pytest.raises(Rejected):
        importer.loopback(uri)


def test_plan_creates_no_experiment_and_server_failure_is_explicit() -> None:
    tracker, coordinator = setup_tracker()
    assert coordinator.execute([item()], "plan")["status"] == "PLANNED"
    tracker.client.create_experiment.assert_not_called()
    tracker.client.get_experiment_by_name.side_effect = MlflowException("unavailable")
    with pytest.raises(MlflowException):
        coordinator.execute([item()], "import")
    tracker.client.create_experiment.assert_not_called()


@pytest.mark.parametrize(
    "mode", ["normal", "interrupted", "conflict", "duplicate", "changed_artifact"]
)
def test_import_reconciliation(mode: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tracker, coordinator = setup_tracker()
    client = tracker.client
    plan = [item()]
    experiment = Mock(
        experiment_id="5",
        lifecycle_stage="active",
        artifact_location="mlflow-artifacts:/5",
        tags={**importer.experiment_tags(plan), importer.BATCH_STATE: "partial"},
    )
    page = type("Page", (list,), {"token": None})()
    client.search_runs.return_value = page
    client.get_experiment.return_value = experiment
    run = Mock()
    run.info.run_id = "id"
    run.info.experiment_id = "5"
    run.info.artifact_uri = "mlflow-artifacts:/5/id/artifacts"
    run.info.start_time = 123
    run.info.lifecycle_stage = "active"
    run.info.status = "RUNNING"
    run.info.run_name = "method"
    run.data.params = {}
    run.data.metrics = {}
    points: dict[str, list[Any]] = {}
    files: list[Any] = []
    client.list_artifacts.return_value = files
    artifact = tmp_path / importer.ARTIFACT

    def create_run(*args: Any, tags: dict[str, str], **kwargs: Any) -> Any:
        run.data.tags = dict(tags)
        page.append(run)
        client.get_experiment_by_name.return_value = experiment
        return run

    def batch(run_id: str, metrics: list[Any] = (), params: list[Any] = ()) -> None:  # type: ignore[assignment]
        for metric in metrics:
            run.data.metrics[metric.key] = metric.value
            points.setdefault(metric.key, []).append(metric)
        for param in params:
            run.data.params[param.key] = param.value

    def log_artifact(_: Any, payload: dict[str, Any], name: str) -> None:
        artifact.write_bytes(encode(payload))
        files.append(Mock(path=importer.ARTIFACT, is_dir=False, file_size=artifact.stat().st_size))

    client.create_run.side_effect = create_run
    client.get_metric_history.side_effect = lambda run_id, key: points[key]
    client.log_batch.side_effect = batch
    client.set_tag.side_effect = lambda run_id, key, value: run.data.tags.__setitem__(key, value)
    client.set_terminated.side_effect = lambda run_id, status: setattr(run.info, "status", status)
    client.set_experiment_tag.side_effect = lambda exp_id, key, value: experiment.tags.__setitem__(
        key, value
    )
    tracker.download_artifact.return_value = artifact

    if mode == "interrupted":
        with monkeypatch.context() as patch:
            patch.setattr(
                ActiveRunContext,
                "log_dict_artifact",
                Mock(side_effect=MlflowException("interrupted artifact transfer")),
            )
            with pytest.raises(MlflowException):
                coordinator.execute(plan, "import")
        assert run.data.tags[importer.STATE] == "pending"
        assert len(points) == 2

    monkeypatch.setattr(ActiveRunContext, "log_dict_artifact", log_artifact)
    result = coordinator.execute(plan, "import")
    assert result["status"] == "IMPORTED"
    assert result["runs"] == {"method": "id"}
    assert run.data.tags["production_approved"] == "false"
    assert run.data.tags["research_only"] == "true"
    assert b"original" in artifact.read_bytes()
    if mode == "conflict":
        run.data.tags[importer.PREFIX + "payload_sha256"] = "changed"
    if mode == "duplicate":
        page.append(run)
    if mode == "changed_artifact":
        artifact.write_bytes(b"x" * artifact.stat().st_size)
    if mode in {"conflict", "duplicate", "changed_artifact"}:
        with pytest.raises(Rejected):
            coordinator.execute(plan, "import")
    else:
        assert coordinator.execute(plan, "import")["status"] == "ALREADY_IMPORTED"
        assert coordinator.execute(plan, "verify")["status"] == "VERIFIED"
    client.create_run.assert_called_once()
    assert all(len(values) == 1 for values in points.values())
    client.create_registered_model.assert_not_called()
    client.create_model_version.assert_not_called()
    client.set_registered_model_alias.assert_not_called()
