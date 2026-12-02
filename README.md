# Insurance Platform

AI-powered insurance application platform with three roles (Client, Agent, Admin) and six microservices.
The design source of truth is [`docs/design/DETAILED_DESIGN.md`](docs/design/DETAILED_DESIGN.md) (SDD v1.0).
Implementation progress is tracked in [`docs/implementation-notes/IMPLEMENTATION_PLAN.md`](docs/implementation-notes/IMPLEMENTATION_PLAN.md).

> **Status: Phase 2 (foundation) complete.** All six services start, migrate their databases and expose health
> endpoints; the Identity service publishes its signing keys. Business endpoints and screens are implemented in
> Phases 3–5. All data is synthetic; the system is not production-ready (SDD A-02).

## Architecture at a glance

| Service | Folder | Database | Local port |
|---|---|---|---|
| Identity and User | `backend/services/identity-user-service` | `identity_db` | 8001 |
| Insurance Product | `backend/services/insurance-product-service` | `product_db` | 8002 |
| Agent | `backend/services/agent-service` | `agent_db` | 8003 |
| Application | `backend/services/application-service` | `application_db` | 8004 |
| Policy and Claims | `backend/services/policy-claims-service` | `policy_claims_db` | 8005 |
| AI Assistance (incl. AI harness) | `backend/services/ai-assistance-service` | `ai_db` | 8006 |
| Gateway (Nginx) | `backend/gateway` | – | 8080 |
| Frontend (React + Vite) | `frontend` | – | via gateway (dev server 5173) |

Shared Python code lives in the `insurance_shared` package (`backend/shared`): configuration, standard errors,
pagination, idempotency, transactional outbox, audit, service HTTP client, JWT verification and role/scope checks,
JSON logging with redaction.

## Prerequisites

- Docker Desktop (or Docker Engine + Compose v2)
- Python 3.12+ and Node.js 22+ (for running tests and tools outside Docker)
- `make`, `openssl`

## Quick start (Docker Compose)

```bash
make env        # creates .env with random local secrets + secrets/jwt_private_key.pem (first time only)
make up         # builds and starts PostgreSQL, MinIO, six services, frontend and gateway
make ps         # all containers should become "healthy"
```

Open **http://localhost:8080**.

| What | URL |
|---|---|
| Application (via gateway) | http://localhost:8080 |
| Gateway health | http://localhost:8080/gateway/health |
| Public signing keys | http://localhost:8080/.well-known/jwks.json |
| Service health (direct, local only) | http://localhost:800N/health/live and `/health/ready` (N = 1…6) |
| Service API docs (direct, local only) | http://localhost:800N/docs |
| MinIO console (local only) | http://localhost:9001 |

## Development without Docker for the services

PostgreSQL and MinIO still come from Compose (`docker compose up -d postgres minio minio-init`).

```bash
make install    # .venv with all backend deps + frontend node_modules
make local-env  # writes .local/env/<service>.env with connection URLs
make migrate    # Alembic upgrade for every service (PGHOST/PGPORT default localhost:5432)
cd backend/services/agent-service
set -a && source ../../../.local/env/agent-service.env && set +a
uvicorn app.main:create_app --factory --port 8003 --reload
```

In VS Code, the **Run and Debug** panel has one launch configuration per service (they use the same
`.local/env/<service>.env` files) and one for the Vite dev server. `cd frontend && npm run dev` serves the UI on
http://localhost:5173 and proxies `/api` to the gateway on port 8080.

## Quality checks (CI equivalent)

```bash
make check      # ruff, formatting, mypy (shared + each service), tsc, eslint, all tests
make test       # tests only
```

Backend tests create and drop their own temporary databases using the PostgreSQL superuser. The Makefile builds
`TEST_PG_ADMIN_URL` from `.env` (`POSTGRES_USER`/`POSTGRES_PASSWORD`, localhost:5432); override it to use another
server. Gateway live tests run when `GATEWAY_URL=http://localhost:8080` is set.

SonarQube: `make sonar-up`, create a token at http://localhost:9000, put it in `.env` as `SONAR_TOKEN`, then
`make sonar`.

## Repository layout

```text
backend/gateway/            Nginx routing, rate limits, security headers + routing tests
backend/shared/             insurance_shared package + tests
backend/services/<service>/ app/, migrations/ (Alembic), tests/, Dockerfile, requirements.txt, README.md
frontend/                   React + Vite + TypeScript SPA, tests/
infrastructure/database/    init.sh / init.sql / grants.sql — six databases, migrator + app roles
infrastructure/storage/     MinIO buckets, encryption, bucket-scoped access keys
infrastructure/scripts/     generate-env, generate-jwt-key, write-local-env
docs/design/                SDD v1.0
docs/implementation-notes/  implementation plan/checklist and assumptions log
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| `POSTGRES_PASSWORD ... run make env` when starting Compose | Run `make env` to create `.env` |
| A service is `unhealthy`, readiness shows `"jwks": "failed"` | The Identity service is not up yet or cannot read `secrets/jwt_private_key.pem`; run `make keys`, then `docker compose restart identity-user-service` |
| Databases were not created | Init scripts run only on an empty volume: `docker compose down -v` (deletes local data) and `make up` |
| Port 5432 already in use (e.g. a local PostgreSQL) | Add `POSTGRES_HOST_PORT=5433` to `.env` and rerun `docker compose up -d` |
| Port 8080 already in use | Stop the other process or change the gateway port in `docker-compose.yml` |
| Backend tests fail with connection errors | Start PostgreSQL (`docker compose up -d postgres`) or set `TEST_PG_ADMIN_URL` |
| `npm ci` peer-dependency error | Use Node 22 and the committed `package-lock.json` |
