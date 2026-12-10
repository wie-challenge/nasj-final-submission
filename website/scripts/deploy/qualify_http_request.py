#!/usr/bin/env python3
"""Isolated qualification HTTP worker; requests and results use pipes only."""
import json
import ctypes
import os
import signal
import sys
import time
import urllib.error
import urllib.request


def perform(spec: dict) -> dict:
    started = time.monotonic()
    result = {"status": 0, "first_token_ms": None, "ndjson_events": [], "assistant_text": "", "request_ids": [], "response_json": None, "set_cookies": [], "error": None}
    if spec.get("ping") is True:
        result["status"] = 200
        return result
    data = json.dumps(spec["body"]).encode() if spec["body"] is not None else None
    req = urllib.request.Request(spec["url"], data=data, method=spec["method"], headers=spec["headers"])
    try:
        with urllib.request.urlopen(req, timeout=spec["timeout"]) as response:
            headers_received = time.monotonic()
            result["http_to_headers_ms"] = round((headers_received - started) * 1000, 2)
            result["status"] = response.status
            result["set_cookies"] = [v.split(";", 1)[0] for v in response.headers.get_all("Set-Cookie", [])]
            if spec["assistant"]:
                size = 0
                while line := response.readline(65537):
                    if len(line) > 65536:
                        raise ValueError("NDJSON line exceeds limit")
                    size += len(line)
                    if size > 1024 * 1024:
                        raise ValueError("NDJSON response exceeds limit")
                    if not line.strip():
                        continue
                    event = json.loads(line)
                    result["ndjson_events"].append(event.get("type", "?"))
                    if event.get("requestId"):
                        result["request_ids"].append(event["requestId"])
                    if event.get("type") == "delta":
                        result["assistant_text"] += event.get("text", "")
                        if result["first_token_ms"] is None:
                            result["first_token_ms"] = round((time.monotonic() - started) * 1000, 2)
            else:
                payload = response.read(4 * 1024 * 1024 + 1)
                if len(payload) > 4 * 1024 * 1024:
                    raise ValueError("response exceeds limit")
                if spec["api"] and payload:
                    try:
                        result["response_json"] = json.loads(payload)
                    except (ValueError, UnicodeDecodeError):
                        pass
            result["http_body_ms"] = round((time.monotonic() - headers_received) * 1000, 2)
    except urllib.error.HTTPError as exc:
        result["status"] = exc.code
        result["error"] = f"HTTP_{exc.code}"
        try:
            result["response_json"] = json.loads(exc.read(32768))
        except (ValueError, UnicodeDecodeError):
            pass
    except Exception as exc:
        result["error"] = type(exc).__name__
    return result


def main() -> None:
    # Fail closed if the supervisor disappears, even on SIGKILL.
    expected_parent = int(sys.argv[1])
    if ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "cannot set parent-death signal")
    if os.getppid() != expected_parent:
        raise SystemExit(1)
    for line in sys.stdin:
        spec = json.loads(line)
        print(json.dumps(perform(spec), separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
