#!/usr/bin/env python3
"""Run a fixed pair of read-only public checks after a successful deployment."""

import http.client
import json
import os
import re
import sys
from pathlib import Path
from time import monotonic


def main():
    origin = os.environ.get("PRODUCTION_PERF_ORIGIN", "")
    if not origin:
        print("::notice::Post-deploy probe skipped. Set the PRODUCTION_PERF_ORIGIN repository variable.")
        return 0
    match = re.fullmatch(r"https://((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63})", origin)
    if not match:
        raise SystemExit("PRODUCTION_PERF_ORIGIN must be one exact HTTPS DNS origin")
    results = []
    for path in ("/api/health/ready", "/"):
        connection = http.client.HTTPSConnection(match[1], timeout=5)
        started = monotonic()
        result = {"path": path, "passed": False}
        try:
            connection.request("GET", path, headers={"User-Agent": "NASJ-post-deploy-probe/1"})
            response = connection.getresponse()
            result["status"] = response.status
            if response.status == 200:
                body = response.read(65536)
                result["passed"] = (
                    json.loads(body).get("status") == "ready" if path != "/"
                    else b"NASJ" in body
                )
        except (OSError, ValueError, AttributeError, http.client.HTTPException) as error:
            result["error"] = type(error).__name__
        finally:
            connection.close()
            result["durationMs"] = round((monotonic() - started) * 1000)
        results.append(result)
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results))
    return 0 if all(row["passed"] for row in results) else 1


if __name__ == "__main__":
    sys.exit(main())
