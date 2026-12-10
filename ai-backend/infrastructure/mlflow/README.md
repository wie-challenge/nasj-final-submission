# Local MLflow Tracking Server

Independent MLflow tracking server (`mlflow==3.18.0`) backed by SQLite and persistent artifact storage (`--serve-artifacts`).

- Bound strictly to `127.0.0.1:${MLFLOW_PORT:-5000}` (suitable for trusted local development only; not a substitute for authentication in shared deployments).
- Separate from NASJ's commercial PostgreSQL database and Nasouj's RabbitMQ/Redis stack.

## Commands

```bash
docker compose -f infrastructure/mlflow/compose.yaml up -d --build
docker compose -f infrastructure/mlflow/compose.yaml ps
docker compose -f infrastructure/mlflow/compose.yaml restart mlflow
docker compose -f infrastructure/mlflow/compose.yaml down
```
