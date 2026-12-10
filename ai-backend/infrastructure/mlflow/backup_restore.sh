#!/usr/bin/env bash
# Superseded. The previous version copied mlflow.db from a running container with `docker cp`,
# which can capture an inconsistent SQLite file, and it had no restore step.
#
#   backup:          bash infrastructure/mlflow/backup.sh [BACKUP_DIR]
#   restore + check: bash infrastructure/mlflow/restore_verify.sh BACKUP_DIR [REPORT_DIR]
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/backup.sh" "$@"
