#!/usr/bin/env bash
# Restore an MLflow backup into SEPARATE volumes on a SEPARATE port and verify it.
#
#   bash infrastructure/mlflow/restore_verify.sh BACKUP_DIR [REPORT_DIR]
#
# Uses compose project "nasj-mlflow-restore" (volumes nasj-mlflow-restore_*) on 127.0.0.1:5001.
# The original "nasj-mlflow" project, its volumes and the backup directory are only read.
# Exit code 0 means MLOPS_BACKUP_RESTORE_PASS for this backup; the JSON report is the evidence.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
BACKUP_DIR="$(cd "${1:?usage: restore_verify.sh BACKUP_DIR [REPORT_DIR]}" && pwd)"
REPORT_DIR="${2:-$BACKUP_DIR/restore-check-$(date -u +%Y%m%dT%H%M%SZ)}"
PROJECT="nasj-mlflow-restore"
PORT="${RESTORE_PORT:-5001}"
COMPOSE=(docker compose -f "$HERE/compose.yaml" -p "$PROJECT")
DB_VOLUME="${PROJECT}_mlflow-db"
ARTIFACT_VOLUME="${PROJECT}_mlflow-artifacts"

[[ "$PORT" != "5000" ]] || { echo "Restore must not use the original port 5000" >&2; exit 2; }
for volume in "$DB_VOLUME" "$ARTIFACT_VOLUME"; do
  if docker volume inspect "$volume" >/dev/null 2>&1; then
    echo "Volume $volume already exists. Remove it first: ${COMPOSE[*]} down -v" >&2
    exit 2
  fi
done

echo "Verifying backup checksums..."
(cd "$BACKUP_DIR" && sha256sum --quiet -c SHA256SUMS)

mkdir -p "$REPORT_DIR"
REPORT_DIR="$(cd "$REPORT_DIR" && pwd)"

"${COMPOSE[@]}" build mlflow
IMAGE="${PROJECT}-mlflow"
docker volume create "$DB_VOLUME" >/dev/null
docker volume create "$ARTIFACT_VOLUME" >/dev/null

echo "Loading backup into $DB_VOLUME and $ARTIFACT_VOLUME..."
docker run --rm --network none --user 0:0 \
  -v "$BACKUP_DIR":/backup:ro -v "$DB_VOLUME":/mlflow/db -v "$ARTIFACT_VOLUME":/mlflow/artifacts \
  --entrypoint sh "$IMAGE" -c '
set -e
cp /backup/mlflow.db /mlflow/db/mlflow.db
cp -a /backup/artifacts/. /mlflow/artifacts/
chown -R 10001:10001 /mlflow/db /mlflow/artifacts
'

MLFLOW_PORT="$PORT" "${COMPOSE[@]}" up -d mlflow
echo "Waiting for restored server on 127.0.0.1:$PORT..."
for _ in $(seq 1 60); do
  status="$(docker inspect -f '{{.State.Health.Status}}' "$("${COMPOSE[@]}" ps -q mlflow)")"
  [[ "$status" == "healthy" ]] && break
  sleep 2
done
[[ "$status" == "healthy" ]] || { echo "Restored server did not become healthy" >&2; exit 1; }

echo "Probing the restored server through the MLflow API..."
CONTAINER="$("${COMPOSE[@]}" ps -q mlflow)"
docker cp "$HERE/restore_api_probe.py" "$CONTAINER":/tmp/restore_api_probe.py
docker exec "$CONTAINER" python /tmp/restore_api_probe.py > "$REPORT_DIR/api-probe.json"

echo "Extracting restored store for comparison..."
RESTORED="$REPORT_DIR/restored-store"
mkdir -p "$RESTORED"
"${COMPOSE[@]}" stop mlflow
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$DB_VOLUME":/src/db:ro -v "$ARTIFACT_VOLUME":/src/artifacts:ro -v "$RESTORED":/dst \
  --entrypoint python "$IMAGE" -c '
import shutil, sqlite3
src = sqlite3.connect("file:/src/db/mlflow.db?mode=ro", uri=True)
dst = sqlite3.connect("/dst/mlflow.db"); src.backup(dst); dst.close(); src.close()
shutil.copytree("/src/artifacts", "/dst/artifacts", symlinks=True)
'

cd "$REPO"
set +e
PYTHONPATH=src python3 -m nasj_ai.mlops.restore_check \
  --original-db "$BACKUP_DIR/mlflow.db" --original-artifacts "$BACKUP_DIR/artifacts" \
  --restored-db "$RESTORED/mlflow.db" --restored-artifacts "$RESTORED/artifacts" \
  --api-probe "$REPORT_DIR/api-probe.json" --report "$REPORT_DIR/restore-report.json"
status=$?
set -e
rm -rf "$RESTORED"
echo "Report: $REPORT_DIR/restore-report.json"
echo "The restored stack is stopped but kept. Remove it with: ${COMPOSE[*]} down -v"
exit "$status"
