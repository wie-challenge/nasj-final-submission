#!/usr/bin/env bash
# Consistent backup of the local NASJ MLflow store (metadata + artifacts).
#
#   bash infrastructure/mlflow/backup.sh [BACKUP_DIR]
#
# The server is stopped for the copy so no run can write half an artifact, then restarted even if
# the copy fails. SQLite is copied with the online backup API, never with a raw file copy.
# The original volumes are mounted read-only and are never modified.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE=(docker compose -f "$HERE/compose.yaml" -p nasj-mlflow)
IMAGE="nasj-mlflow-mlflow"
DB_VOLUME="nasj-mlflow_mlflow-db"
ARTIFACT_VOLUME="nasj-mlflow_mlflow-artifacts"
BACKUP_DIR="${1:-$PWD/backups/mlflow-$(date -u +%Y%m%dT%H%M%SZ)}"

if [[ -e "$BACKUP_DIR" && -n "$(ls -A "$BACKUP_DIR" 2>/dev/null)" ]]; then
  echo "Refusing to write into non-empty $BACKUP_DIR" >&2
  exit 2
fi
for volume in "$DB_VOLUME" "$ARTIFACT_VOLUME"; do
  docker volume inspect "$volume" >/dev/null 2>&1 || { echo "Missing volume $volume" >&2; exit 2; }
done
docker image inspect "$IMAGE" >/dev/null 2>&1 || "${COMPOSE[@]}" build mlflow
mkdir -p "$BACKUP_DIR"
BACKUP_DIR="$(cd "$BACKUP_DIR" && pwd)"

was_running=false
if [[ -n "$("${COMPOSE[@]}" ps -q --status running mlflow 2>/dev/null)" ]]; then
  was_running=true
  "${COMPOSE[@]}" stop mlflow
fi
restart() { if [[ "$was_running" == true ]]; then "${COMPOSE[@]}" start mlflow >/dev/null; fi; }
trap restart EXIT

docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$DB_VOLUME":/src/db:ro \
  -v "$ARTIFACT_VOLUME":/src/artifacts:ro \
  -v "$BACKUP_DIR":/dst \
  --entrypoint python "$IMAGE" -c '
import shutil, sqlite3
src = sqlite3.connect("file:/src/db/mlflow.db?mode=ro", uri=True)
dst = sqlite3.connect("/dst/mlflow.db")
src.backup(dst)
result = dst.execute("PRAGMA integrity_check").fetchone()[0]
dst.close(); src.close()
if result != "ok":
    raise SystemExit(f"integrity_check failed: {result}")
shutil.copytree("/src/artifacts", "/dst/artifacts", symlinks=True)
print("integrity_check: ok")
'

(
  cd "$BACKUP_DIR"
  find . -type f ! -name SHA256SUMS ! -name backup-manifest.json -print0 \
    | sort -z | xargs -0 sha256sum > SHA256SUMS
)
cat > "$BACKUP_DIR/backup-manifest.json" <<JSON
{
  "created_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "source_volumes": ["$DB_VOLUME", "$ARTIFACT_VOLUME"],
  "image_id": "$(docker image inspect -f '{{.Id}}' "$IMAGE")",
  "mlflow_version": "3.18.0",
  "files": $(wc -l < "$BACKUP_DIR/SHA256SUMS"),
  "sha256sums_sha256": "$(sha256sum "$BACKUP_DIR/SHA256SUMS" | cut -d' ' -f1)"
}
JSON
echo "Backup written to $BACKUP_DIR"
