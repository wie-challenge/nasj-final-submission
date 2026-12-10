#!/usr/bin/env python3
"""Narrow jq-compatible evaluator for the D5 crypto fixture in its disposable guest."""

from __future__ import annotations

import json
import re
import sys


def record_value(record: dict) -> dict:
    return record["verificationResult"]


def evaluate(expression: str, data, args: dict):
    compact = " ".join(expression.split())
    if ".[] .verificationResult" in compact and "predicateType==\"https://slsa.dev/provenance/v1\"" in compact:
        values = []
        for item in data:
            value = record_value(item)
            statement = value["statement"]
            invocation = value["signature"]["certificate"]["runInvocationURI"]
            predicate = statement["predicate"]
            if statement["predicateType"] == "https://slsa.dev/provenance/v1" and invocation == predicate["runDetails"]["metadata"]["invocationId"]:
                values.append(invocation)
        values = sorted(set(values))
        if len(values) != 1:
            return None
        return values[0]
    if "map(.verificationResult)" in compact and "all(.[]; .statement.predicateType==$type" in compact:
        records = [record_value(item) for item in data]
        invocation = args["invocation"]
        if not records or not all(item["statement"]["predicateType"] == args["type"] and
                                  item["signature"]["certificate"]["runInvocationURI"] == invocation
                                  for item in records):
            return None
        predicates = {json.dumps(item["statement"]["predicate"], sort_keys=True) for item in records}
        return json.loads(next(iter(predicates))) if len(predicates) == 1 else None
    if ".schema==1 and .repository==$repo" in compact and ".artifact_name==" in compact:
        valid = (
            data.get("schema") == 1 and data.get("repository") == args["repo"] and
            data.get("source_sha") == args["sha"] and data.get("source_ref") == "refs/heads/main" and
            data.get("workflow") == ".github/workflows/ci.yml" and
            data.get("run_id") == args["run"] and data.get("run_attempt") == args["attempt"] and
            data.get("bundle_sha256") == args["digest"] and
            data.get("artifact_name") == f"production-release-{args['attempt']}" and
            isinstance(data.get("zip_digest"), str) and re.fullmatch(r"sha256:[a-f0-9]{64}", data["zip_digest"]) and
            isinstance(data.get("size_in_bytes"), int) and 0 < data["size_in_bytes"] <= 1073741824 and
            data.get("artifact_id", 0) > 0 and isinstance(data.get("artifact_id"), int)
        )
        return data["artifact_id"] if valid else None
    if ".id==$b.artifact_id" in compact:
        b = args["b"]
        return all((
            data.get("id") == b.get("artifact_id"),
            data.get("workflow_run", {}).get("id") == b.get("run_id"),
            data.get("workflow_run", {}).get("head_sha") == b.get("source_sha"),
            data.get("workflow_run", {}).get("head_branch") == "main",
            data.get("name") == b.get("artifact_name"),
            data.get("digest") == b.get("zip_digest"),
            data.get("size_in_bytes") == b.get("size_in_bytes"),
            data.get("expired") is False,
        ))
    if ".id==$run and .run_attempt==$attempt" in compact:
        return all((
            data.get("id") == args["run"], data.get("run_attempt") == args["attempt"],
            data.get("head_sha") == args["sha"], data.get("head_branch") == "main",
            data.get("event") == "push", data.get("path") == ".github/workflows/ci.yml",
            data.get("repository", {}).get("full_name") == args["repo"],
            data.get("head_repository", {}).get("full_name") == args["repo"],
            (data.get("status") == "in_progress" and data.get("conclusion") is None) or
            (data.get("status") == "completed" and data.get("conclusion") == "success"),
        ))
    if "def done($name)" in compact:
        def done(name: str) -> bool:
            matches = [job for job in data.get("jobs", []) if job.get("name") == name]
            return (len(matches) == 1 and matches[0].get("run_id") == args["run"] and
                    matches[0].get("run_attempt") == args["attempt"] and
                    matches[0].get("status") == "completed" and matches[0].get("conclusion") == "success")
        return done("required") and done("release")
    raise ValueError("filter is outside the qualification jq compatibility subset")


def main(argv: list[str]) -> int:
    args: dict = {}
    raw = compact = expect = False
    remaining = []
    i = 0
    while i < len(argv):
        token = argv[i]
        if token in ("-e", "--exit-status"):
            expect = True
        elif token in ("-r", "--raw-output"):
            raw = True
        elif token in ("-c", "--compact-output"):
            compact = True
        elif token.startswith("-") and not token.startswith("--") and len(token) > 2:
            short = token[1:]
            if set(short) <= {"e", "r", "c"}:
                expect = expect or "e" in short
                raw = raw or "r" in short
                compact = compact or "c" in short
            else:
                raise ValueError(f"unsupported option: {token}")
        elif token == "--arg":
            args[argv[i + 1]] = argv[i + 2]
            i += 2
        elif token == "--argjson":
            args[argv[i + 1]] = json.loads(argv[i + 2])
            i += 2
        elif token.startswith("-"):
            raise ValueError(f"unsupported option: {token}")
        else:
            remaining = argv[i:]
            break
        i += 1
    if not remaining:
        raise ValueError("missing filter")
    expression = " ".join(remaining)
    data = json.load(sys.stdin)
    value = evaluate(expression, data, args)
    truthy = value is not None and value is not False and value != []
    if expect and not truthy:
        return 1
    if value is not None:
        if raw and isinstance(value, str):
            print(value)
        else:
            print(json.dumps(value, separators=(",", ":") if compact else None))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        print(f"QUALIFICATION_JQ_REJECTED: {error}", file=sys.stderr)
        raise SystemExit(2)
