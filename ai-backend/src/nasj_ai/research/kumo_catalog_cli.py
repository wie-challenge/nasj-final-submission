"""Plan and publish the private Kumo research descriptor."""

import argparse
import fcntl
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from mlflow.exceptions import MlflowException
from pydantic import ValidationError

from nasj_ai.mlops.tracking import ExperimentTracker

from .archive import JSON_LIMIT, Rejected, create_private, require
from .kumo_catalog import CANDIDATE, VERSION, ResearchDescriptor, build_descriptor
from .kumo_history import Evidence, build_plan, digest
from .kumo_mlflow import DEFAULT_PACKAGE, TRACKING_URI, HistoricalTracker, loopback
from .kumo_package import open_regular
from .kumo_store import (
    DEFAULT_STORAGE,
    encode,
    private,
    storage_path,
    sync_directory,
)

DEFAULT_CATALOG = DEFAULT_STORAGE.parents[1] / "catalog"
FILENAME = "research-descriptor.json"
STAGING = ".research-descriptor.pending"


def descriptor_bytes(descriptor: ResearchDescriptor) -> bytes:
    return encode(descriptor.model_dump(mode="json"))


def verify_descriptor(path: Path, expected: bytes) -> None:
    private(path, directory=False)
    with open_regular(path) as handle:
        actual = handle.read(JSON_LIMIT + 1)
    require(len(actual) <= JSON_LIMIT, "Oversized research descriptor")
    ResearchDescriptor.model_validate_json(actual)
    require(actual == expected, "Descriptor conflicts with verified sources or implementation")


def catalog_directory(storage: Path, package: Path, *, create: bool = False) -> Path:
    storage = storage_path(storage)
    package = package.expanduser().resolve()
    packages = package.parent.parent
    require(
        not storage.is_relative_to(packages) and not packages.is_relative_to(storage),
        "Catalog must be separate from the frozen package store",
        "SECURITY_REJECTION",
    )
    return storage_path(storage / CANDIDATE / VERSION, create=create)


def publish(directory: Path, expected: bytes) -> tuple[str, bool]:
    target, stage = directory / FILENAME, directory / STAGING
    lock = directory / ".lock"
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "r+b") as handle:
        private(lock, directory=False)
        fcntl.flock(handle, fcntl.LOCK_EX)
        recovered = stage.exists() or stage.is_symlink()
        if recovered:
            private(stage, directory=False)
        if target.exists() or target.is_symlink():
            verify_descriptor(target, expected)
            if recovered:
                stage.unlink()
                sync_directory(directory)
            return "ALREADY_CREATED", recovered
        if recovered:
            stage.unlink()
        try:
            with create_private(stage) as handle_out:
                handle_out.write(expected)
                handle_out.flush()
                os.fsync(handle_out.fileno())
            verify_descriptor(stage, expected)
            stage.rename(target)
            sync_directory(directory)
        finally:
            stage.unlink(missing_ok=True)
        verify_descriptor(target, expected)
        return "CREATED", recovered


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("plan", "create", "verify", "status"))
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--storage", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--tracking-uri", default=TRACKING_URI)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        loopback(args.tracking_uri)
        package = args.package.expanduser()
        evidence = Evidence(package)
        with redirect_stdout(sys.stderr):
            tracker = HistoricalTracker(ExperimentTracker(args.tracking_uri))
            verified = tracker.execute(build_plan(evidence), "verify")
        descriptor = build_descriptor(evidence, verified)
        expected = descriptor_bytes(descriptor)
        directory = catalog_directory(args.storage, package, create=args.operation == "create")
        target = directory / FILENAME
        result: dict[str, Any] = {
            "candidate": descriptor.candidate,
            "candidate_version": descriptor.candidate_version,
            "descriptor": str(target),
            "descriptor_identity": descriptor.descriptor_identity,
            "descriptor_sha256": digest(expected),
            "registration_status": descriptor.registration_status,
            "canonical_run_id": descriptor.historical.canonical_run_id,
            "experiment_id": descriptor.historical.experiment_id,
        }
        if args.operation == "create":
            result["status"], result["recovered_interrupted_publication"] = publish(
                directory, expected
            )
        elif args.operation == "plan":
            result["status"] = "PLANNED"
        elif not target.exists() and not target.is_symlink():
            raise Rejected("Research descriptor is absent", "NOT_CREATED")
        else:
            verify_descriptor(target, expected)
            result["status"] = "VERIFIED"
    except Rejected as exc:
        print(encode({"status": exc.code, "error": str(exc)}).decode().rstrip(), file=sys.stderr)
        return {"SECURITY_REJECTION": 4, "NOT_CREATED": 6}.get(exc.code, 3)
    except (ValidationError, KeyError, TypeError, ValueError):
        print('{"status":"INVALID_DESCRIPTOR_OR_SOURCE"}', file=sys.stderr)
        return 3
    except (MlflowException, OSError):
        print('{"status":"IO_OR_TRACKING_FAILURE"}', file=sys.stderr)
        return 5
    if args.json:
        print(encode(result).decode().rstrip())
    else:
        print(f"{result['status']} {target}\n{descriptor.registration_status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
