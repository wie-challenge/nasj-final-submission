"""Bounded reader for the frozen Kumo tar format."""

import hashlib
import io
import json
import os
import re
import tarfile
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any, BinaryIO

CHUNK = 1024 * 1024
JSON_LIMIT = 256 * 1024
MEMBER_LIMIT = 128 * CHUNK
STREAM_LIMIT = 531 * CHUNK
PATH_LIMIT = 240
PAX_LIMIT = 1024


class Rejected(ValueError):
    """An integrity or security check failed."""

    def __init__(self, message: str, code: str = "INTEGRITY_FAILURE") -> None:
        super().__init__(message)
        self.code = code


def require(condition: object, message: str, code: str = "INTEGRITY_FAILURE") -> None:
    if not condition:
        raise Rejected(message, code)


def parse_json(data: bytes) -> dict[str, Any]:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result = dict(pairs)
        require(len(result) == len(pairs), "Duplicate JSON keys")
        return result

    def bad_constant(_: str) -> None:
        raise Rejected("Non-finite JSON number")

    try:
        value = json.loads(data, object_pairs_hook=unique, parse_constant=bad_constant)
    except (ValueError, RecursionError) as exc:
        raise Rejected("Invalid JSON document") from exc
    if not isinstance(value, dict):
        raise Rejected("Expected a JSON object")
    return value


def safe_path(name: str) -> str:
    require(
        len(name) <= PATH_LIMIT
        and all(
            re.fullmatch(r"[A-Za-z0-9_.-]+", part) and part not in {".", ".."}
            for part in name.split("/")
        ),
        "Unsafe archive path",
        "SECURITY_REJECTION",
    )
    return name


def pax_path(data: bytes) -> str | None:
    records: dict[bytes, bytes] = {}
    while data:
        length, separator, _ = data.partition(b" ")
        require(
            separator and length.isdigit() and len(length) <= 4,
            "Invalid PAX framing",
            "SECURITY_REJECTION",
        )
        size = int(length)
        require(
            len(length) + 4 <= size <= len(data) and data[size - 1] == 10,
            "Invalid PAX record length",
            "SECURITY_REJECTION",
        )
        key, separator, value = data[len(length) + 1 : size - 1].partition(b"=")
        require(
            separator and key in {b"mtime", b"path"} and key not in records,
            "Unsupported or duplicate PAX key",
            "SECURITY_REJECTION",
        )
        records[key] = value
        data = data[size:]
    require(
        re.fullmatch(rb"[0-9]+(?:\.[0-9]+)?", records.get(b"mtime", b"")),
        "Invalid PAX mtime",
        "SECURITY_REJECTION",
    )
    try:
        return safe_path(records[b"path"].decode("ascii")) if b"path" in records else None
    except UnicodeError as exc:
        raise Rejected("Non-ASCII PAX path", "SECURITY_REJECTION") from exc


def create_private(path: Path) -> BinaryIO:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    return os.fdopen(fd, "wb")


class SingleGzip(io.RawIOBase):
    """Decode exactly one gzip stream with bounded output and strict EOF."""

    def __init__(self, source: BinaryIO) -> None:
        self.source = source
        self.decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        self.pending = b""

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        while not self.decoder.eof:
            compressed = self.pending or self.source.read(64 * 1024)
            require(compressed, "Truncated gzip stream")
            try:
                data = self.decoder.decompress(compressed, len(buffer))
            except zlib.error as exc:
                raise Rejected("Invalid gzip stream") from exc
            self.pending = self.decoder.unconsumed_tail
            if self.decoder.eof:
                require(
                    not self.decoder.unused_data and not self.source.read(1),
                    "Unexpected compressed trailing data",
                )
            if data:
                buffer[: len(data)] = data
                return len(data)
        return 0


class TarStream:
    def __init__(self, source: BinaryIO) -> None:
        self.source = source
        self.remaining = STREAM_LIMIT

    def read(self, size: int, *, exact: bool = True) -> bytes:
        require(0 <= size <= self.remaining, "Decompressed size limit", "SECURITY_REJECTION")
        data = self.source.read(size)
        self.remaining -= len(data)
        require(not exact or len(data) == size, "Truncated tar stream")
        return data

    def members(self, member_count: int, pax_count: int) -> Iterator[tuple[str, int]]:
        pending = False
        override = None
        logical = physical = 0
        while (header := self.read(512)) != bytes(512):
            try:
                info = tarfile.TarInfo.frombuf(header, "ascii", "strict")
            except (tarfile.HeaderError, UnicodeError) as exc:
                raise Rejected("Invalid tar header") from exc
            require(
                not info.linkname and 0 <= info.size <= MEMBER_LIMIT,
                "Unsafe member size or link target",
                "SECURITY_REJECTION",
            )
            if info.type == tarfile.XHDTYPE:
                physical += 1
                require(
                    not pending
                    and physical <= pax_count
                    and info.name == "././@PaxHeader"
                    and 0 < info.size <= PAX_LIMIT,
                    "Unexpected PAX header",
                    "SECURITY_REJECTION",
                )
                override = pax_path(self.read(info.size))
                pending = True
            else:
                require(
                    info.type == tarfile.REGTYPE and logical < member_count,
                    "Unexpected member type or count",
                    "SECURITY_REJECTION",
                )
                logical += 1
                name = safe_path(override or info.name)
                require(
                    name.startswith("nasj-kumo/"), "Unexpected archive root", "SECURITY_REJECTION"
                )
                pending, override = False, None
                yield name.removeprefix("nasj-kumo/"), info.size
            require(not any(self.read(-info.size % 512)), "Invalid tar padding")
        require(
            not pending and (logical, physical) == (member_count, pax_count),
            "Archive inventory mismatch",
        )
        require(self.read(512) == bytes(512), "Missing tar terminator")
        trailing = self.read(10241, exact=False)
        require(
            len(trailing) <= 10240 and len(trailing) % 512 == 0 and not any(trailing),
            "Unexpected tar trailing data",
        )

    def member(self, size: int, output: Path | None, retain: bool) -> tuple[str, bytes]:
        digest = hashlib.sha256()
        retained = bytearray()
        if output is not None:
            missing = []
            parent = output.parent
            while not parent.exists():
                missing.append(parent)
                parent = parent.parent
            for directory in reversed(missing):
                directory.mkdir(mode=0o700)
        handle = create_private(output) if output is not None else None
        try:
            for offset in range(0, size, CHUNK):
                data = self.read(min(CHUNK, size - offset))
                digest.update(data)
                if retain:
                    retained.extend(data)
                if handle is not None:
                    handle.write(data)
        finally:
            if handle is not None:
                handle.close()
        return digest.hexdigest(), bytes(retained)
