"""Canonical RFC 8785-style JSON canonicalization and SHA-256 digest.

The digest scope is the device event without transport-only ``received_at``. Digest-bearing
fixtures are restricted to strings, booleans, null, safe integers and containers of those,
so the Python and TypeScript encoders are required to produce identical UTF-8 bytes.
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
    if value is None or isinstance(value, (bool, str)):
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
            raise ValueError("digest object keys must be valid Unicode strings") from error
        for key in keys:
            if not isinstance(key, str):
                raise ValueError("digest object keys must be strings")
            member = value[key]
            if member is None or isinstance(member, (bool, str, int, float, Mapping, list)):
                result[key] = _canonical(member)
            else:
                raise ValueError(f"unsupported digest value type: {type(member)!r}")
        return result
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    raise ValueError(f"unsupported digest value type: {type(value)!r}")


def canonical_json(value: Any) -> str:
    """Serialize a restricted JSON value with sorted keys and no insignificant space."""
    return json.dumps(
        _canonical(value),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=False,
    )


def canonical_digest(value: Any) -> str:
    """Return the lowercase hex SHA-256 of the canonical UTF-8 JSON encoding."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def device_event_digest_scope(event: Mapping[str, Any]) -> dict[str, Any]:
    """Return the digest-relevant view of a device event (drops ``received_at``)."""
    return {key: value for key, value in event.items() if key not in DIGEST_EXCLUDED_FIELDS}


def digest_device_event(event: Mapping[str, Any]) -> str:
    """Compute the canonical ``jcs-sha256`` digest of a device event."""
    return canonical_digest(device_event_digest_scope(event))
