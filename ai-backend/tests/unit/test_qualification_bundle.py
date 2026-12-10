from __future__ import annotations

import hashlib
import io
import json
import subprocess
import tarfile
from pathlib import Path

import pytest

from nasj_ai.mlops import qualification_bundle
from nasj_ai.mlops.qualification_bundle import (
    METADATA_NAME,
    create_bundle,
    install_bundle,
)


def _bundle(path: Path, files: dict[str, bytes]) -> None:
    source = path.parent / "bundle-source"
    for name, data in files.items():
        file_path = source / name
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(data)
    metadata = {
        "schema_version": 1,
        "uncompressed_size_bytes": sum(len(data) for data in files.values()),
        "contents": [
            {
                "path": name,
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
            for name, data in sorted(files.items())
        ],
    }
    manifest = source / METADATA_NAME
    manifest.write_text(json.dumps(metadata), encoding="utf-8")
    with tarfile.open(path, "w:gz") as archive:
        for name in files:
            archive.add(source / name, arcname=name)
        archive.add(manifest, arcname=METADATA_NAME)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_qualification_bundle_installs_only_review_inputs(tmp_path: Path) -> None:
    archive = tmp_path / "qualification.tar.gz"
    _bundle(
        archive,
        {
            "data/processed/wellness/manifest.json": b"{}",
            "data/sources/wisdm.yaml": b"license: CC BY 4.0\n",
            "models/artifacts/wellness/manifest.json": b"{}",
            "iot/embedded/models/model_fp32.hpp": b"test model header",
        },
    )
    repository = tmp_path / "ai-backend"
    repository.mkdir()

    install_bundle(archive, repository, expected_sha256=_digest(archive))

    assert (repository / "data/processed/wellness/manifest.json").read_bytes() == b"{}"
    assert (repository / "data/sources/wisdm.yaml").read_bytes() == b"license: CC BY 4.0\n"
    assert (repository / "models/artifacts/wellness/manifest.json").read_bytes() == b"{}"
    assert (tmp_path / "iot/embedded/models/model_fp32.hpp").read_bytes() == b"test model header"


def test_qualification_bundle_rejects_unallowlisted_or_traversal_paths(tmp_path: Path) -> None:
    archive = tmp_path / "qualification.tar.gz"
    _bundle(
        archive,
        {
            "../outside.txt": b"no",
            "data/processed/wellness/manifest.json": b"{}",
            "data/sources/wisdm.yaml": b"license: CC BY 4.0\n",
            "models/artifacts/wellness/manifest.json": b"{}",
            "iot/embedded/models/model_fp32.hpp": b"test model header",
        },
    )
    with pytest.raises(ValueError, match="not allowlisted"):
        install_bundle(archive, tmp_path / "ai-backend", expected_sha256=_digest(archive))


def test_qualification_bundle_rejects_content_tampering(tmp_path: Path) -> None:
    archive = tmp_path / "qualification.tar.gz"
    _bundle(
        archive,
        {
            "data/processed/wellness/manifest.json": b"{}",
            "data/sources/wisdm.yaml": b"license: CC BY 4.0\n",
            "models/artifacts/wellness/manifest.json": b"{}",
            "iot/embedded/models/model_fp32.hpp": b"test model header",
        },
    )
    source = tmp_path / "tampered"
    source.mkdir()
    with (
        tarfile.open(archive, "r:gz") as original,
        tarfile.open(source / "bad.tar.gz", "w:gz") as changed,
    ):
        for member in original.getmembers():
            stream = original.extractfile(member) if member.isfile() else None
            if member.name == "data/processed/wellness/manifest.json":
                assert stream is not None
                member.size = len(b"[]")
                changed.addfile(member, io.BytesIO(b"[]"))
            elif stream is not None:
                changed.addfile(member, stream)
            else:
                changed.addfile(member)
    with pytest.raises(ValueError, match="integrity mismatch"):
        bad_archive = source / "bad.tar.gz"
        install_bundle(bad_archive, tmp_path / "ai-backend", expected_sha256=_digest(bad_archive))


def test_qualification_bundle_rejects_untrusted_archive_digest(tmp_path: Path) -> None:
    archive = tmp_path / "qualification.tar.gz"
    _bundle(
        archive,
        {
            "data/processed/wellness/manifest.json": b"{}",
            "data/sources/wisdm.yaml": b"license: CC BY 4.0\n",
            "models/artifacts/wellness/manifest.json": b"{}",
            "iot/embedded/models/model_fp32.hpp": b"test model header",
        },
    )
    with pytest.raises(ValueError, match="trusted digest"):
        install_bundle(archive, tmp_path / "ai-backend", expected_sha256="0" * 64)


def test_qualification_bundle_rejects_existing_stale_files(tmp_path: Path) -> None:
    archive = tmp_path / "qualification.tar.gz"
    _bundle(
        archive,
        {
            "data/processed/wellness/manifest.json": b"{}",
            "data/sources/wisdm.yaml": b"license: CC BY 4.0\n",
            "models/artifacts/wellness/manifest.json": b"{}",
            "iot/embedded/models/model_fp32.hpp": b"test model header",
        },
    )
    repository = tmp_path / "ai-backend"
    install_bundle(archive, repository, expected_sha256=_digest(archive))
    (repository / "data/processed/stale.bin").write_bytes(b"stale")
    with pytest.raises(ValueError, match="outside this exact bundle"):
        install_bundle(archive, repository, expected_sha256=_digest(archive))
    (repository / "data/processed/stale.bin").unlink()
    (repository / "data/processed/stale-empty-directory").mkdir()
    with pytest.raises(ValueError, match="outside this exact bundle"):
        install_bundle(archive, repository, expected_sha256=_digest(archive))


def test_qualification_bundle_bounds_gzip_expansion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "compressed.tar.gz"
    payload = b"x" * 4096
    info = tarfile.TarInfo("data/processed/wellness/large.bin")
    info.size = len(payload)
    with tarfile.open(archive, "w:gz") as tar:
        tar.addfile(info, io.BytesIO(payload))
    monkeypatch.setattr(qualification_bundle, "MAX_TAR_STREAM_BYTES", 512)
    with pytest.raises(ValueError, match="decompressed tar size limit"):
        install_bundle(archive, tmp_path / "ai-backend", expected_sha256=_digest(archive))


def test_qualification_bundle_preflights_all_temporary_paths(tmp_path: Path) -> None:
    archive = tmp_path / "qualification.tar.gz"
    _bundle(
        archive,
        {
            "data/processed/wellness/manifest.json": b"{}",
            "data/sources/wisdm.yaml": b"license: CC BY 4.0\n",
            "models/artifacts/wellness/manifest.json": b"{}",
            "iot/embedded/models/model_fp32.hpp": b"test model header",
        },
    )
    repository = tmp_path / "ai-backend"
    header_parent = tmp_path / "iot/embedded/models"
    header_parent.mkdir(parents=True)
    protected = tmp_path / "protected.txt"
    protected.write_text("preserve", encoding="utf-8")
    (header_parent / "model_fp32.hpp.qualification-tmp").symlink_to(protected)
    with pytest.raises(ValueError, match="temporary path exists"):
        install_bundle(archive, repository, expected_sha256=_digest(archive))
    assert protected.read_text(encoding="utf-8") == "preserve"
    assert not (repository / "data/processed").exists()


def test_qualification_bundle_creation_is_reproducible(tmp_path: Path) -> None:
    root = tmp_path / "ai-backend"
    iot = tmp_path / "iot"
    (root / "data/processed/wellness").mkdir(parents=True)
    (root / "data/sources").mkdir(parents=True)
    (root / "models/artifacts/wellness").mkdir(parents=True)
    header = iot / "embedded/models/model_fp32.hpp"
    header.parent.mkdir(parents=True)
    (root / "data/processed/wellness/manifest.json").write_text(
        '{"dataset_name":"fixture","dataset_version":"1",'
        '"preprocessing_version":"2","generator_version":"3",'
        '"config_checksum":"abc","source_metadata":{"archive_sha256":"def"}}',
        encoding="utf-8",
    )
    (root / "data/sources/wisdm.yaml").write_text("license: CC BY 4.0\n", encoding="utf-8")
    (root / "models/artifacts/wellness/manifest.json").write_text("{}", encoding="utf-8")
    header.write_bytes(b"test model")

    for repository in (root, iot):
        subprocess.run(["git", "init", "-q", str(repository)], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(repository),
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.test",
                "commit",
                "--allow-empty",
                "-qm",
                "fixture",
            ],
            check=True,
        )

    first = create_bundle(
        repository_root=root,
        iot_header=header,
        output=tmp_path / "one.tar.gz",
    )
    second = create_bundle(
        repository_root=root,
        iot_header=header,
        output=tmp_path / "two.tar.gz",
    )
    assert first["archive"]["sha256"] == second["archive"]["sha256"]
    assert first["contents"] == second["contents"]
    assert first["dataset_lineage"][0]["preprocessing_version"] == "2"
    assert first["dataset_lineage"][0]["generator_version"] == "3"
    assert first["dataset_lineage"][0]["config_checksum"] == "abc"
    assert first["dataset_lineage"][0]["source_archive_sha256"] == "def"
    with pytest.raises(ValueError, match="outside both source repositories"):
        create_bundle(
            repository_root=root,
            iot_header=header,
            output=root / "data" / "sources" / "should-not-replace.yaml",
        )
