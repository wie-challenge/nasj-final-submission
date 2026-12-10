FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir "mlflow==3.18.0" \
    && groupadd -g 10001 mlflow \
    && useradd -u 10001 -g 10001 -m -s /usr/sbin/nologin mlflow \
    && mkdir -p /mlflow/db /mlflow/artifacts \
    && chown -R 10001:10001 /mlflow

USER 10001:10001
WORKDIR /mlflow
EXPOSE 5000

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=2)"]

CMD ["mlflow", "server", "--backend-store-uri", "sqlite:////mlflow/db/mlflow.db", "--default-artifact-root", "mlflow-artifacts:/", "--artifacts-destination", "/mlflow/artifacts", "--serve-artifacts", "--host", "0.0.0.0", "--port", "5000", "--allowed-hosts", "localhost:5000,127.0.0.1:5000,mlflow:5000", "--cors-allowed-origins", "http://127.0.0.1:5000,http://localhost:5000"]
