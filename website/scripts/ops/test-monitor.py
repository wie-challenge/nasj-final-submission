"""Exercise monitor.sh worker-status JSON alerting for FAILED outbox and QUARANTINED webhooks."""

import json
from pathlib import Path
import re
import subprocess
import sys

monitor_text = Path(__file__).with_name("monitor.sh").read_text(encoding="utf-8")
match = re.search(
    r"python3 -c '\n(.*?)\n'; then",
    monitor_text,
    flags=re.DOTALL,
)
assert match, "Could not locate worker-status python3 check in monitor.sh"
check_code = match.group(1)


def run_check(payload: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", check_code],
        input=payload,
        text=True,
        capture_output=True,
        timeout=10,
    )


healthy = run_check(
    json.dumps(
        {
            "counts": [{"status": "DELIVERED", "_count": 5}, {"status": "FAILED", "_count": 0}],
            "oldestPendingAgeMs": 0,
            "failed": [],
            "quarantinedWebhooks": 0,
        }
    )
)
assert healthy.returncode == 0, healthy.stderr

outbox_failed = run_check(
    json.dumps(
        {
            "counts": [{"status": "FAILED", "_count": 2}],
            "oldestPendingAgeMs": 0,
            "failed": [{"id": "evt-1", "attempts": 5, "lastErrorCode": "LOCAL_CONSUMER_FAILED"}],
            "quarantinedWebhooks": 0,
        }
    )
)
assert outbox_failed.returncode == 1
assert "NASJ_MONITOR_OUTBOX_FAILED count=2" in outbox_failed.stderr

webhook_quarantined = run_check(
    json.dumps(
        {
            "counts": [{"status": "DELIVERED", "_count": 1}],
            "oldestPendingAgeMs": 0,
            "failed": [],
            "quarantinedWebhooks": 3,
        }
    )
)
assert webhook_quarantined.returncode == 1
assert "NASJ_MONITOR_WEBHOOK_QUARANTINED count=3" in webhook_quarantined.stderr

malformed = run_check("{not-json")
assert malformed.returncode != 0

print("Monitor worker-status alerting checks passed")
