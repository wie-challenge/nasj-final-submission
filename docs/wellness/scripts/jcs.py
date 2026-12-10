"""Dependency-free RFC 8785-style canonical JSON and the ``jcs-sha256`` digest.

The digest scope is the device event with transport-only ``received_at`` removed. Digest
fixtures never contain floating point values, so the Python and TypeScript encoders must
produce identical UTF-8 bytes for every shared fixture.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

DIGEST_ALGORITHM = "jcs-sha256"
DIGEST_EXCLUDED_FIELDS = frozenset({"received_at"})
MAX_SAFE_INTEGER = 9_007_199_254_740_991


def _canonical(value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value
    if isinstance(value, int):
        if abs(value) > MAX_SAFE_INTEGER:
            raise ValueError("digest integers must stay within the JavaScript safe range")
        return value
    if isinstance(value, float):
        raise ValueError("digest payloads must not contain floating point values")
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        try:
            keys = sorted(value, key=lambda key: key.encode("utf-16-be"))
        except (AttributeError, UnicodeEncodeError) as error:
            raise ValueError("canonical JSON object keys must be valid Unicode strings") from error
        for key in keys:
            if not isinstance(key, str):
                raise ValueError("digest object keys must be strings")
            result[key] = _canonical(value[key])
        return result
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    raise ValueError(f"unsupported digest value type: {type(value)!r}")


def canonical_json(value: Any) -> str:
    return json.dumps(
        _canonical(value),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=False,
    )


def canonical_digest(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def device_event_digest_scope(event: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in event.items() if key not in DIGEST_EXCLUDED_FIELDS}


def digest_device_event(event: Mapping[str, Any]) -> str:
    return canonical_digest(device_event_digest_scope(event))
