FROM ghcr.io/astral-sh/uv:0.13.1 AS uv
FROM python:3.12-slim AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY scripts/fetch_kumo_model.py ./scripts/fetch_kumo_model.py
RUN uv sync --frozen --no-dev --no-editable
RUN python scripts/fetch_kumo_model.py --output /app/models/artifacts/wellness/anomaly/kumo/pretrained/upstream_5724bc9d0459

FROM python:3.12-slim
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
ENV NASJ_AI_KUMO_CHECKPOINT_PATH=/app/models/artifacts/wellness/anomaly/kumo/pretrained/upstream_5724bc9d0459/final_model.pth
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/models /app/models
COPY knowledge ./knowledge
USER 10001:10001
EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health/ready', timeout=2)"]
CMD ["uvicorn", "nasj_ai.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8001", "--no-access-log"]
