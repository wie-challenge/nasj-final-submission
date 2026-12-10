# NASJ AI backend

The Python side of NASJ. It does three jobs:

1. **Nasouj**, the assistant inside the website. The website's API puts a chat request on RabbitMQ, a worker in this folder answers it with a language model, and the answer streams back to the browser through the website.
2. **Wellness ML.** Dataset engineering, activity-recognition models and anomaly detection for the artisans' wellbeing work. One of the anomaly models is NVIDIA's Kumo-Anomaly.
3. **MLOps.** Experiment tracking, a model registry with approval gates, signed release packages and the qualification evidence for those models.

This folder is `ai-backend/` in the NASJ repository. Its source repository is private: <https://github.com/wie-challenge/ai-backend>. The website's NestJS API owns users, permissions and business records. This service is only called server to server and never from a browser.

## Where things stand

| Part | State |
| --- | --- |
| Nasouj (`assistant_v1`) | Works end to end and is the engine the website uses. The [plan](docs/nasouj-assistant-plan.md) still lists switching it on in production as open. |
| Older engine (`assistant/`) | Not connected to the website. The plan lists retiring it as a decision still waiting on the team. |
| Wellness ML | Datasets, activity models and the anomaly comparison are built and documented. This API does not serve any of them. |
| Kumo-Anomaly | Research only. The pinned checkpoint is in the repository, and `GET /api/v1/wellness/kumo/status` reports it present, checks its digest and says inference is disabled. In our evaluation, simple statistical baselines scored higher than the fine-tuned model on the archived synthetic tests and cost far less to run (see the [paper draft](research-paper/README.md)). |
| MLOps | Tracking, registry gates, signed release and activation, qualification bundles, restore checks and monitoring exist and are tested. Production activation of Kumo is denied ([handover](docs/kumo-research-handover.md)). |

Every document is indexed by topic in [docs/README.md](docs/README.md).

## Run it with Docker

This is how the website's assistant runs. You need Docker. From this folder:

```bash
python scripts/setup_local.py     # writes a private .env with random secrets
docker compose up --build -d
```

Compose starts four services. The API runs in production mode with its docs page disabled. The API and the worker both run as a non-root user on a read-only filesystem with all capabilities dropped. Every port is bound to `127.0.0.1`.

| Service | What it does | Local address |
| --- | --- | --- |
| `api` | FastAPI app: health checks and the service API | <http://127.0.0.1:8001/health/ready> |
| `worker` | The Nasouj worker (`nasj_ai.assistant_v1.worker`). Reads queue `nasouj.chat.v1` | none |
| `rabbitmq` | The queue between the website and the worker | `amqp://nasj_ai:<password>@127.0.0.1:5672/nasj`. Management UI: <http://127.0.0.1:15672> |
| `redis` | Cache only. No persistence, 256 MB cap, least-recently-used eviction | `redis://:<password>@127.0.0.1:6379/0` |

The passwords are in `.env`. RabbitMQ keeps its queues in the `rabbitmq-data` volume. This is a local setup, not a deployment. Real operation needs private networking, TLS, secret rotation, separate RabbitMQ users per service and monitoring.

`setup_local.py` writes a private `.env` (mode 0600) with a random service key and the RabbitMQ and Redis passwords. If `.env` already exists, it only adds missing settings and never changes or prints existing values. Configure the same service key server-side in NestJS. Never put it in a public Next.js variable or browser storage.

### Connect the website

The website and the worker must use the same broker and virtual host. Either point the website's `ASSISTANT_AMQP_URL` at this RabbitMQ (see the [website README](../website/README.md#nasouj-assistant-opt-in)), or set `NASJ_CHAT_AMQP_URL` so the worker joins the website's broker.

### Choose a model

`NASJ_CHAT_PROVIDER` picks the worker's provider.

| Value | Needs | Notes |
| --- | --- | --- |
| `fake` (default) | Nothing | Canned test replies in English, French and Arabic, so everything runs without a key. |
| `ollama` | A running Ollama server (`NASJ_CHAT_OLLAMA_URL`) and `NASJ_CHAT_MODEL` | From Compose the worker reaches the host's Ollama at `host.docker.internal:11434`. |
| `openai_compatible` | `NASJ_CHAT_API_KEY` and `NASJ_CHAT_MODEL` | NVIDIA Build by default (`NASJ_CHAT_API_BASE_URL`). Only `integrate.api.nvidia.com`, `api.openai.com` and `api.groq.com` are accepted. A fallback model, if set, must differ from the primary. |

Compose passes only the provider, the Ollama URL, the model name and the broker URL to the worker, so it can run `fake` or `ollama`. To use NVIDIA-hosted models, run the worker from a virtual environment (below) so it reads the `NASJ_CHAT_*` settings in `.env`. Create a key at build.nvidia.com, add it to your own `.env` and never commit it:

```bash
NASJ_CHAT_PROVIDER=openai_compatible
NASJ_CHAT_API_KEY=nvapi-...
NASJ_CHAT_MODEL=<model id copied from the model's page on build.nvidia.com>
```

[`.env.example`](.env.example) lists every setting: the fallback model, the website's tools URL, vision, voice and image generation. By default the worker allows 20 requests a minute, 500 a day and 1 USD of spend a day (`NASJ_CHAT_MAX_REQUESTS_PER_MINUTE`, `NASJ_CHAT_MAX_REQUESTS_PER_DAY`, `NASJ_CHAT_MAX_DAILY_SPEND_USD`). Restart the worker after changing `.env`.

### How the worker handles a request

The worker answers with mandatory replies. If a reply cannot be routed, it counts that as a delivery failure, stops generating and rejects the request without requeueing. If a client disconnects before the provider emits its first event, the worker cannot see the missing reply queue until it publishes. Provider work is bounded by the earlier of the request deadline and `NASJ_CHAT_PROVIDER_TIMEOUT_SECONDS` (55 seconds by default, which is also the maximum). The provider stream is closed on completion, failure and timeout.

## Develop

You need Python 3.12 or newer and pip 25.1 or newer. CI tests 3.12 and 3.14. Check with `python --version`. On Windows, if `python` is older, use `py -3.13`. Create the virtual environment once:

```powershell
# Windows (PowerShell)
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[wellness,mlops,release,training]" --group dev
```

```bash
# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[wellness,mlops,release,training]" --group dev
```

- Dependencies are declared in `pyproject.toml`. `--group dev` adds the test and lint tools. The extras are optional: the core install is enough for Nasouj, and the production Docker image installs only the core.
- `.venv/` is ignored by Git.
- After someone adds a dependency to `pyproject.toml`, run the install line again.
- The Docker image and CI install from `uv.lock` for exact, repeatable versions. Whoever changes dependencies should also update the lock file (`uv lock`) so CI and Docker match.

With the environment active, run the pieces outside Docker:

```bash
docker compose up -d rabbitmq redis   # the queue and the cache
python -m nasj_ai.assistant_v1.worker # the Nasouj worker the website uses
uvicorn nasj_ai.main:create_app --factory --host 127.0.0.1 --port 8001 --reload --no-access-log
```

`NASJ_CHAT_AMQP_URL` has no default. Compose fills it in, but outside Docker you set it yourself, to the value of `NASJ_AI_RABBITMQ_URL` in `.env`. In development the API serves an explorer at <http://127.0.0.1:8001/docs>.

### The older engine

The `assistant/` package is the engine from before `assistant_v1`. The website does not use it, and it listens on its own queue, `nasouj.chat.requests`. To try it:

```bash
python -m nasj_ai.assistant.worker                                                    # terminal 1
python scripts/send_test_message.py --role ASSOCIATION_COORDINATOR "Bonjour Nasouj"   # terminal 2
```

The script plays the part of NestJS: it publishes one request, prints the streamed answer, then a `done` line with the model and profile used. Roles: `BUYER_REPRESENTATIVE`, `ASSOCIATION_COORDINATOR`, `PLATFORM_ADMIN`, `NASJ_OPERATOR`. Locales: `--locale ar|fr|en`. This engine reads `NASJ_AI_LLM_PROVIDER`: `fake` echoes your message, and `nvidia` needs `NASJ_AI_LLM_API_KEY` and `NASJ_AI_CHAT_MODEL`. It allows `NASJ_AI_LLM_REQUESTS_PER_MINUTE` model calls a minute (default 35), counted in Redis across workers. It cannot test the worker the website uses.

## Layout

```text
src/nasj_ai/
  main.py                 App factory and health routes
  api/router.py           Service-authenticated /api/v1 router
  core/                   Settings, service-key auth, body limit, safe errors, logging
  schemas/common.py       Strict base model for request and response schemas
  assistant_v1/           Nasouj as the website uses it: worker, router, providers, tools,
                          profiles/, knowledge/, safeguards, speech, images
  assistant/              The older engine (see above)
  wellness/               Datasets, canonical contracts, activity and anomaly models
                          (including the Kumo adapter), embedded export, summaries
  mlops/                  MLflow tracking, registry gates, signed release and activation,
                          qualification bundles, recovery, monitoring
  research/               Private Kumo research import, catalog, history, MLflow ingestion
tests/
  unit/                   Assistant, wellness, MLOps and research tests
  integration/            HTTP boundary: auth, validation, limits, redaction
scripts/                  Local setup, content checker, OpenAPI export, dataset and model
                          qualification, Kumo diagnostics, release and deploy helpers
configs/                  mlops/ and wellness/ run configurations
contracts/wellness/       Wellness wire contract v1, vendored from ../docs/wellness
data/                     Dataset source manifests and policy. Raw data is not stored in Git
models/                   Model policy. The pinned Kumo checkpoint is under artifacts/
evaluation/               assistant/ test questions and results/
infrastructure/mlflow/    Local MLflow tracking server (Docker Compose)
research/kumo/            Isolated Kumo-Anomaly environment, its own uv project
research-paper/           Manuscript draft, evidence ledger and audits
docs/                     Plans, runbooks, MLOps guide, wellness and Kumo documents
.github/workflows/        CI: lint, type checks, tests, dependency audit, release packaging
```

## API

| Method | Path | Access |
| --- | --- | --- |
| GET | `/health/live`, `/health/ready` | Public, minimal response |
| GET | `/api/v1/wellness/kumo/status` | Service bearer key. Reports whether the pinned Kumo checkpoint is present and matches its digest. Never runs the model |
| `*` | `/api/v1/...` | Service bearer key (`Authorization: Bearer <NASJ_AI_SERVICE_API_KEY>`) |

Chat traffic goes through RabbitMQ, not HTTP. Apart from the Kumo status route, no `/api/v1` feature routes exist yet. Every future one will require the service key, reject unknown fields, limit request size (default 64 KiB) and never echo rejected input or log request bodies. The integration tests check these rules.

## Wellness, Kumo and MLOps

- **Datasets.** Raw datasets are not stored in Git (`data/raw/` is ignored). Source manifests are in `data/sources/`. To fetch and inspect one: `uv run --extra wellness python -m nasj_ai.wellness.datasets download --source wisdm`, then `inspect`. See the [dataset guide](docs/wellness-datasets.md).
- **Experiment tracking.** `docker compose -f infrastructure/mlflow/compose.yaml up -d --build` starts MLflow on <http://127.0.0.1:5000>. The [MLOps guide](docs/mlops.md) covers the registry, approvals, release packages, activation and restore checks.
- **Kumo.** Kumo-Anomaly needs PyTorch, so it runs in its own `uv` project: `cd research/kumo && uv sync --python 3.12`. The pinned checkpoint is tracked under `models/artifacts/wellness/anomaly/kumo/pretrained/`, and the [research handover](docs/kumo-research-handover.md) records what passed its checks and what was denied.
- **Research paper.** [`research-paper/`](research-paper/README.md) holds the manuscript draft, the evidence ledger and the audits.
- **Contracts.** `contracts/wellness/v1/` is vendored from [`../docs/wellness`](../docs/wellness/README.md). `python scripts/verify_wellness_contracts.py` checks it against its manifest.

## Check your work

CI runs these. With the virtual environment active:

```bash
ruff check .
ruff format --check .
mypy src tests scripts
pytest
python scripts/verify_wellness_contracts.py
python scripts/check_content.py        # Nasouj knowledge articles and test questions
python scripts/export_openapi.py       # regenerates docs/openapi.json
docker compose config --quiet          # after python scripts/setup_local.py
```

With uv instead of pip, run `uv sync --locked --all-extras` once and prefix each command with `uv run`.

On Windows, `test_setup_preserves_existing_private_configuration` fails because Windows can't set Unix file permissions (`0600`). It passes on Linux and in CI. Two Nasouj tests that compare against the website's event contract skip unless the `website/` folder sits next to this one, as it does in the NASJ repository.
