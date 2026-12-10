"""Minimal Draft 2020-12 JSON Schema validator for the wellness contract.

Only the keywords exercised by ``contracts/wellness/v1`` are implemented. This is a
reference validator for shared fixtures, not a general-purpose schema engine. Consumer
repositories additionally validate with Ajv (TypeScript) and Pydantic (Python).
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})$"
)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class SchemaStore:
    """Loads every ``*.schema.json`` in a directory and resolves ``$ref`` targets."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.by_id: dict[str, dict[str, Any]] = {}
        self.by_path: dict[Path, dict[str, Any]] = {}
        for path in sorted(self.root.glob("*.schema.json")):
            document = json.loads(path.read_text(encoding="utf-8"))
            self.by_path[path.resolve()] = document
            identifier = document.get("$id")
            if isinstance(identifier, str):
                self.by_id[identifier] = document

    def document(self, name: str) -> tuple[dict[str, Any], Path]:
        path = (self.root / name).resolve()
        return self.by_path[path], path


def _is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _matches_type(value: Any, name: str) -> bool:
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "integer":
        return _is_integer(value) or (isinstance(value, float) and value.is_integer())
    if name == "number":
        return _is_number(value)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "null":
        return value is None
    return False


def _json_equal(left: Any, right: Any) -> bool:
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def _resolve(
    reference: str,
    document: dict[str, Any],
    document_path: Path,
    store: SchemaStore,
) -> tuple[dict[str, Any], dict[str, Any], Path]:
    file_part, _, fragment = reference.partition("#")
    if file_part:
        target_path = (document_path.parent / file_part).resolve()
        target_document = store.by_path.get(target_path)
        if target_document is None:
            raise KeyError(f"unresolved $ref {reference!r} from {document_path.name}")
        document = target_document
        document_path = target_path
    if fragment:
        if not fragment.startswith("/"):
            raise KeyError(f"unsupported $ref fragment {fragment!r}")
        target: Any = document
        for part in fragment.lstrip("/").split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            target = target[part]
        if not isinstance(target, dict):
            raise KeyError(f"$ref {reference!r} did not resolve to an object")
        return target, document, document_path
    return document, document, document_path


def _validate(
    instance: Any,
    schema: dict[str, Any],
    *,
    document: dict[str, Any],
    document_path: Path,
    store: SchemaStore,
    pointer: str,
) -> list[str]:
    errors: list[str] = []

    if "$ref" in schema:
        target, target_document, target_path = _resolve(
            schema["$ref"], document, document_path, store
        )
        return _validate(
            instance,
            target,
            document=target_document,
            document_path=target_path,
            store=store,
            pointer=pointer,
        )

    expected = schema.get("type")
    if expected is not None:
        names = expected if isinstance(expected, list) else [expected]
        if not any(_matches_type(instance, name) for name in names):
            errors.append(f"{pointer}: expected type {names}, got {type(instance).__name__}")
            return errors

    if "const" in schema and not _json_equal(instance, schema["const"]):
        errors.append(f"{pointer}: expected const {schema['const']!r}")

    if "enum" in schema and not any(_json_equal(instance, option) for option in schema["enum"]):
        errors.append(f"{pointer}: value {instance!r} is not in {schema['enum']!r}")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{pointer}: shorter than minLength {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{pointer}: longer than maxLength {schema['maxLength']}")
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            errors.append(f"{pointer}: does not match pattern {schema['pattern']!r}")
        fmt = schema.get("format")
        if fmt == "date-time":
            if _TIMESTAMP_RE.match(instance) is None or not _parse_timestamp(instance):
                errors.append(f"{pointer}: invalid RFC 3339 date-time {instance!r}")
        elif fmt == "date":
            if _DATE_RE.match(instance) is None or not _parse_date(instance):
                errors.append(f"{pointer}: invalid date {instance!r}")

    if _is_number(instance):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{pointer}: below minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{pointer}: above maximum {schema['maximum']}")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{pointer}: fewer than minItems {schema['minItems']}")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(f"{pointer}: more than maxItems {schema['maxItems']}")
        if schema.get("uniqueItems"):
            seen: list[Any] = []
            for item in instance:
                if any(_json_equal(item, previous) for previous in seen):
                    errors.append(f"{pointer}: duplicate array item")
                    break
                seen.append(item)
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(instance):
                errors.extend(
                    _validate(
                        item,
                        item_schema,
                        document=document,
                        document_path=document_path,
                        store=store,
                        pointer=f"{pointer}/{index}",
                    )
                )

    if isinstance(instance, dict):
        required = schema.get("required", [])
        for name in required:
            if name not in instance:
                errors.append(f"{pointer}: missing required property {name!r}")

        properties = schema.get("properties", {})
        for name, value in instance.items():
            if name in properties:
                errors.extend(
                    _validate(
                        value,
                        properties[name],
                        document=document,
                        document_path=document_path,
                        store=store,
                        pointer=f"{pointer}/{name}",
                    )
                )
                continue
            additional = schema.get("additionalProperties", True)
            if additional is False:
                errors.append(f"{pointer}: unknown property {name!r}")
            elif isinstance(additional, dict):
                errors.extend(
                    _validate(
                        value,
                        additional,
                        document=document,
                        document_path=document_path,
                        store=store,
                        pointer=f"{pointer}/{name}",
                    )
                )

        property_names = schema.get("propertyNames")
        if isinstance(property_names, dict):
            for name in instance:
                errors.extend(
                    _validate(
                        name,
                        property_names,
                        document=document,
                        document_path=document_path,
                        store=store,
                        pointer=f"{pointer}/<propertyName>",
                    )
                )

    for member in schema.get("allOf", []):
        errors.extend(
            _validate(
                instance,
                member,
                document=document,
                document_path=document_path,
                store=store,
                pointer=pointer,
            )
        )

    if "anyOf" in schema:
        if not any(
            not _validate(
                instance,
                member,
                document=document,
                document_path=document_path,
                store=store,
                pointer=pointer,
            )
            for member in schema["anyOf"]
        ):
            errors.append(f"{pointer}: does not match any anyOf branch")

    if "oneOf" in schema:
        matches = sum(
            1
            for member in schema["oneOf"]
            if not _validate(
                instance,
                member,
                document=document,
                document_path=document_path,
                store=store,
                pointer=pointer,
            )
        )
        if matches != 1:
            errors.append(f"{pointer}: matched {matches} oneOf branches, expected exactly 1")

    if "if" in schema:
        condition_failed = bool(
            _validate(
                instance,
                schema["if"],
                document=document,
                document_path=document_path,
                store=store,
                pointer=pointer,
            )
        )
        branch = schema.get("else") if condition_failed else schema.get("then")
        if isinstance(branch, dict):
            errors.extend(
                _validate(
                    instance,
                    branch,
                    document=document,
                    document_path=document_path,
                    store=store,
                    pointer=pointer,
                )
            )

    return errors


def _parse_timestamp(value: str) -> bool:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _parse_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def validate(
    instance: Any,
    schema_name: str,
    store: SchemaStore,
) -> list[str]:
    """Validate ``instance`` against a named schema file and return JSON-pointer errors."""
    document, path = store.document(schema_name)
    return _validate(
        instance,
        document,
        document=document,
        document_path=path,
        store=store,
        pointer="#",
    )
