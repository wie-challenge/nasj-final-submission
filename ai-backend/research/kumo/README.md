# Isolated Kumo-Anomaly Research Environment

This directory contains a **separate** `uv` project and lockfile (`pyproject.toml` + `uv.lock`) for running NVIDIA `Kumo-Anomaly` (`kumo-anomaly==1.0.1`, pinned commit `ad459475d1302fc8365e7117e39837a8ecb6a7e3`) on CPU-only PyTorch (`torch==2.7.1`), completely isolated from `ai-backend/`'s core Nasouj dependencies (`numpy<2` vs `numpy>=2`).

## Setup

```bash
cd ai-backend/research/kumo
uv sync --python 3.12
```
