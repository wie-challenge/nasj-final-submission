# NASJ

An artisan supply-chain, traceability and wellbeing platform, built for the **TSYP14 Women And Rural
Agriculture Innovation Challenge**. The declared primary entry is **Track 2** (supply-chain
fragmentation and limited direct market access); occupational wellbeing is the secondary
**Track 3** concept ([track register](website/docs/competition/ELIGIBILITY_AND_TRACK_REGISTER.md)).

**Live prototype:** <https://nasj-platform.ddns.net> (readiness: <https://nasj-platform.ddns.net/api/health/ready>)

NASJ lets a buyer organization request crafted goods, lets artisans answer with voluntary offers,
and then follows the order through production, quality control, shipment and receipt. Every step is
role-scoped and written to an append-only audit trail. A multilingual AI assistant, **Nasouj**, helps
each role use the platform. A wellbeing module and a research-grade ML and MLOps stack
(**Kumo**) explore occupational-health monitoring for artisans.

## What is real, simulated, research-only, or not built

| Area | Status | Notes |
|---|---|---|
| Identity, organizations, roles, consent, audit trail | Implemented and tested | Better Auth, MFA, scoped delegation, append-only audit |
| Buyer RFQ → offer → production → QA → shipment → receipt | Implemented and tested | Synthetic by design: the database rejects live provenance |
| Payments and settlement | **Simulated** | No bank connection, no verified payment. See [scope and limits](website/docs/00-project/scope-and-boundaries.md) |
| Nasouj assistant (chat, tools, attachments, voice, buyer agent mode) | Implemented, opt-in | Chat stays unavailable until the server sets `ASSISTANT_AMQP_URL`; the default model provider is a fake echo |
| Wellbeing pages for artisans and associations | **Simulated readings** | Produced by the API, stored as `SIMULATED`, only when `WELLBEING_DEMO_ENABLED=true`. No device is connected |
| Kumo anomaly model and MLOps governance | **Research only** | Production activation is denied. See [Kumo and MLOps](#ai-ml-and-mlops) |
| Verified payments, physical wearable data, live pilot | Not built | See [known gaps](website/docs/08-backlog-and-acceptance/known-gaps.md) |

## Architecture

![Production architecture: visitors reach the active website slot through Nginx; website and AI releases use separate restricted SSH identities, and the AI controller coordinates through the website deployment lock.](docs/diagrams/png/01-architecture.png)

Browser → Next.js → same-origin `/api` → NestJS → PostgreSQL. A database-local worker consumes audit
events. Nasouj runs as a separate Python worker behind RabbitMQ and Redis, called server-to-server
only. Production is a single VPS behind Nginx with native systemd services and blue-green activation.
Read the [production architecture and security report](docs/architecture/architecture-report.md) for
the design, trade-offs, evidence and limits.

## Repository layout

| Path | Contents | Main technologies |
|---|---|---|
| [`website/`](website/README.md) | Web app, API, shared contracts, tests, deployment tooling | Next.js 16, React 19, NestJS 11, Prisma 7, PostgreSQL, Better Auth, Zod |
| [`ai-backend/`](ai-backend/README.md) | Nasouj assistant, wellness ML (Kumo and lightweight models), MLOps | Python 3.12+, FastAPI, RabbitMQ, Redis, scikit-learn, MLflow |
| [`docs/`](docs/README.md) | Cross-project documentation: architecture, diagrams, runbook, wellness contracts | Markdown, SVG/PNG |

Each project keeps its own tooling and lockfile. Run its commands from inside its folder.

## AI, ML and MLOps

- **Nasouj** ([plan](ai-backend/docs/nasouj-assistant-plan.md)): role-aware chat over RabbitMQ using
  NVIDIA-hosted (OpenAI-compatible) or local Ollama models, read-only tools over the user's own data,
  photo/PDF reading, voice input and read-aloud, and a buyer agent mode whose actions each need explicit
  confirmation. Arabic, French and English.
- **Wellness ML** ([index](ai-backend/docs/README.md)): canonical wellness data contracts
  ([`docs/wellness`](docs/wellness/README.md)), dataset engineering, activity-recognition baselines
  (random forest, small MLP, embedded export) and anomaly detection that compares statistical
  baselines with NVIDIA's Kumo-Anomaly diffusion model.
- **MLOps** ([guide](ai-backend/docs/mlops.md)): MLflow tracking and registry with approval safeguards,
  signed release packages, positive authorization at activation and rollback, reproducible
  qualification bundles, restore checks, model-health monitoring and a private research recovery path.
- **Findings, stated plainly** ([research paper](ai-backend/research-paper/README.md),
  [handover](ai-backend/docs/kumo-research-handover.md)): fine-tuning improved Kumo over its pretrained
  checkpoint, but simple causal statistical baselines scored higher on the archived synthetic metrics and
  are far cheaper to run. Synthetic events are not clinical labels. Kumo therefore stays research-only
  and production activation is denied.

## Run it locally

Website: Node 24, pnpm 11.3.0 and Docker.

```bash
cd website
pnpm install --frozen-lockfile
pnpm dev          # http://localhost:3000/auth/login
```

Local credentials are written to `website/.local/dev-credentials.json`. Details: [website README](website/README.md).

AI backend: Python 3.12+ and Docker.

```bash
cd ai-backend
python scripts/setup_local.py     # creates a private .env with random secrets
docker compose up --build -d      # API, assistant worker, RabbitMQ, Redis
```

The API answers on `http://127.0.0.1:8001/health/ready`. Without a model key the assistant runs with a
fake provider. Details: [AI backend README](ai-backend/README.md).

## Quality checks

```bash
# website/
pnpm lint && pnpm typecheck && pnpm test
pnpm test:integration        # needs Docker
pnpm test:e2e                # needs Docker and Chromium

# ai-backend/  (virtual environment with the wellness, mlops, release and training extras; see its README)
ruff check . && ruff format --check . && mypy src tests scripts && pytest
```

## Documentation

Start at the [documentation map](docs/README.md). The most useful entry points:

| Need | Read |
|---|---|
| What the product is and what it deliberately is not | [Overview](website/docs/00-project/overview.md), [scope and limits](website/docs/00-project/scope-and-boundaries.md) |
| Production design, security and evidence limits | [Architecture report](docs/architecture/architecture-report.md) |
| Operating and recovering the deployment | [Operations runbook](docs/operations/operations-runbook.md) |
| Kumo research and its governance | [Research paper](ai-backend/research-paper/README.md), [handover](ai-backend/docs/kumo-research-handover.md) |
| Challenge package, track and evidence register | [Competition documents](website/docs/competition/PHASE1_TECHNICAL_REPORT.md) |

## Licensing and provenance

No project-wide license file has been declared yet. Third-party material keeps its own terms: the pinned
Kumo upstream checkpoint is Apache-2.0 (license file beside it under
`ai-backend/models/artifacts/wellness/anomaly/kumo/pretrained/`), and public dataset licenses are recorded in
`ai-backend/data/sources/`. How this repository was assembled from the team's source repositories is
recorded in [docs/PROVENANCE.md](docs/PROVENANCE.md).
