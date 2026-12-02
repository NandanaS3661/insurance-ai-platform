# Implementation Plan — Phase 1

Status: **awaiting approval** · Source of truth: `docs/design/DETAILED_DESIGN.md` (SDD v1.0) · Date: 2026-12-01

## 1. Inputs found in the workspace

| File | Content |
|---|---|
| `docs/design/DETAILED_DESIGN.md` | SDD v1.0 — 17 sections, 6 services, 27 business tables + 3 shared technical tables per DB, 157 endpoints, 62 screens, 36 Mermaid diagrams, decisions D-01…D-43, design changes DC-01…DC-09 |
| (outside the repo) `tools/validate_sql.py`, `tools/assemble.py`, `sdd_parts/` | Scripts and drafts used to build and verify the SDD; not part of the application |

There is no application source code yet. No OpenAPI YAML files exist; they will be generated from the FastAPI services and committed to `docs/api/`.

## 2. Technology stack (from the SDD; exact versions pinned in Phase 2)

| Layer | Technology | SDD reference |
|---|---|---|
| Services | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async) + asyncpg, Alembic, httpx | §1.5, §11.2 |
| Auth | Argon2id (`argon2-cffi`), RS256 JWT (`PyJWT` + `cryptography`) | §2, §12.1 |
| Database | PostgreSQL 16, one database per service | §1.6 |
| Documents | MinIO (S3 API) via `boto3` | §5.2 AP-D7, §12.5 |
| Gateway | Nginx | §1.1, §12.3, §12.7 |
| AI | Anthropic Python SDK behind `ModelClient`; models via env (`claude-sonnet-5-5`, `claude-haiku-5-5`) | §7.3 |
| Frontend | React + Vite + TypeScript, React Router, TanStack Query, React Hook Form + Zod, Axios, MUI | §8.1 |
| Tests | pytest (+ httpx AsyncClient, respx, schemathesis), Vitest + RTL + MSW, Playwright, axe-core | §13 |
| Quality | Ruff (lint + format), mypy, ESLint, Prettier, `tsc`, SonarQube (`sonar-project.properties`) | §13.3 |
| Runtime | Docker Compose (Postgres, MinIO, Nginx, 6 services, 6 workers where needed, frontend, SonarQube profile) | §14 Phase 0 |

## 3. Final folder structure (proposed)

Your requested layout, adapted where the SDD requires (differences marked ★):

```text
insurance-platform/
├── README.md  .gitignore  .env.example  docker-compose.yml  Makefile  sonar-project.properties
├── .vscode/                      launch.json (debug each service), tasks.json, extensions.json
├── docs/
│   ├── detailed-design/          DETAILED_DESIGN.md (moved from docs/design/)
│   ├── architecture/             architecture overview + diagrams extracted from the SDD
│   ├── api/                      openapi/<service>.yaml (generated from code, checked in CI)
│   ├── database/                 ER diagrams + migration guide
│   ├── workflows/                workflow catalogue (links to SDD §9)
│   ├── ai-harness/               harness guide, prompt-change process, eval guide
│   └── implementation-notes/     this plan, decisions log, assumptions log
├── backend/
│   ├── gateway/                  nginx.conf, conf.d/ (routes, rate limits), tests/ (routing tests), README.md
│   ├── shared/                   ★ one installable package `insurance_shared` with subpackages:
│   │   ├── common/               config, errors, pagination, idempotency, outbox, http client, state-machine helper
│   │   ├── security/             JWT verify, service tokens, role/scope dependencies
│   │   ├── logging/              JSON logging, request-id middleware, redaction
│   │   └── schemas/              shared Pydantic models (error body, page, document types, event envelope)
│   └── services/
│       ├── identity-user-service/      app/ tests/ migrations/ Dockerfile requirements.txt README.md
│       ├── insurance-product-service/  (same layout)
│       ├── agent-service/              (same layout)
│       ├── application-service/        (same layout + app/storage/)
│       ├── policy-claims-service/      (same layout + app/storage/, worker entry point)
│       └── ai-assistance-service/      (same layout) ★ the AI harness lives here:
│           └── app/ harness/{orchestrator, tasks, prompts, context, tools, guards, session, telemetry}
│                    models/{base.py, claude_adapter.py, fake.py}
│               knowledge/  evals/{datasets, runner, reports}
├── frontend/                     src/{app, components, features/{auth,client,agent,admin,products,applications,
│                                 policies,claims,ai-assistant}, pages, routes, services, hooks, context, types, utils}
│                                 public/ tests/ package.json README.md
├── infrastructure/
│   ├── database/                 init.sql (6 databases + migrator/app roles per service)
│   ├── storage/                  MinIO bucket and policy setup script
│   └── scripts/                  dev helpers (migrate-all, seed-all, wait-for)
└── tests/
    ├── integration/              multi-service tests (pytest)
    ├── contract/                 consumer contract schemas + provider verification
    └── end-to-end/               Playwright suites (client, agent, admin)
```

★ **Deviation 1 — no top-level `ai-harness/`.** SDD §7 places the harness inside the AI Assistance Service (prompts, tools, guards, evals are its code). A separate top-level folder would split one service across two places. `docs/ai-harness/` holds the documentation instead.
★ **Deviation 2 — `backend/shared` is one Python package** with the four requested subfolders as subpackages (SDD `libs/common`), so every service installs it the same way.
★ **Deviation 3 — no `infrastructure/monitoring/` yet.** SDD §11.8 makes metrics optional in v1; the folder is created when monitoring is implemented (no empty folders).

## 4. Requirements-to-files checklist

Each line is ticked only after its tests have been run and observed passing.

### Phase 2 — Foundation (verified 2026-12-01)
- [x] Repo skeleton, `.gitignore`, `.env.example`, `Makefile`, `.vscode/` (settings, launch per service, tasks), `requirements-dev.txt`, `sonar-project.properties`, root README — *verified: `make help`, `make check`*
- [x] `infrastructure/database/{init.sh,init.sql,grants.sql}` — 6 DBs, `<svc>_migrator` / `<svc>_app` roles — *verified on PostgreSQL 16: ran twice (idempotent); `identity_app` refused on `product_db`; `agent_app` can INSERT but not UPDATE `audit_events`, cannot CREATE TABLE*
- [x] `backend/shared` (`insurance_shared`) — errors, pagination/sort, request-id + JSON logging + redaction, JWT verify, role/scope dependencies, service tokens, HTTP client with retry/circuit breaker, idempotency, audit, outbox + dispatcher, state machine, health, app factory, technical-table DDL, test helpers — *verified: 39 tests (incl. real PostgreSQL), ruff, mypy strict*
- [x] Six service skeletons (app factory, config, Alembic with base migration, health, Dockerfile, README, tests) + Identity JWKS endpoint (ID-07) — *verified: 19 tests (health, every-route-protected, migrations up/down/up); all six started natively with app roles → `/health/ready` 200 with database + JWKS ok*
- [x] `backend/gateway` — routing table (§1.1), `/internal/*` 404, unknown `/api/*` 404, 12 MB uploads, rate limits, correlation id, security headers, document routes — *verified: 22 static tests; 2 live tests skipped (nginx not available here)*
- [x] `docker-compose.yml` — Postgres (+init), MinIO (+ buckets, SSE, scoped keys), six services, frontend, gateway, SonarQube profile — *verified: `docker compose config` valid. **Not started here: Docker Hub image pulls are blocked in this environment** (`docker build` fails at `FROM`); first full start-up happens on your machine*
- [x] `frontend` skeleton — Vite + TS + MUI + router + API client (single-flight refresh) + layouts + guards + login (S-01) — *verified: tsc, eslint, prettier, 12 Vitest tests, `npm run build`*
- [x] CI-equivalent `make check` — ruff, format check, mypy (shared + 6 services), tsc, eslint, prettier, pytest (shared, services, gateway), vitest — *verified: exit 0*

### Phase 3 — Backend services (SDD dependency order)
| Order | Service | Files | SDD | Tests |
|---|---|---|---|---|
| 1 ✅ | identity-user-service | models, migrations, seeds, ID-01…ID-32, ID-AUD/STA, JWKS, service tokens | §2 | T-ID-01…16 — *verified 2026-12-01: 39 tests, mypy, ruff; live: migrate (migrator role) → seed → login/cookie (app role)* |
| 2 ✅ | insurance-product-service | versions, rules engine, quotes, PR-01…PR-34, immutability trigger | §3 | T-PR-01…16 — *verified 2026-12-01: 100 tests (66 engine unit, 26 API/RBAC/internal, 8 DB/foundation incl. trigger + unique-index + schema drift), mypy, ruff; mutation check (half-even rounding, removed draft guard) makes tests fail* |
| 3 | agent-service | agents, assignments, access rules, AG-01…AG-34 | §4 | T-AG-01…14 |
| 4 | application-service | state machine, documents (MinIO), revisions, info requests, AP-01…AP-41, outbox `ApplicationClosed` | §5 | T-AP-01…20 |
| 5 | policy-claims-service | issuance saga, renewals, claims, jobs worker, PC-01…PC-34 | §6 | T-PC-01…18 |
Each: Dockerfile, README, OpenAPI export, contract tests against its consumers.

### Phase 4 — Frontend
- [ ] Shared components (§8.5), all 62 screens (§8.8) wired to real APIs, guards, states (§8.4) — T-FE-01…12
  - [x] **Delivered early at the user's request (2026-12-02)** — screens for the services that exist: P-01/P-02, C-02, C-03/C-04, C-05 (live re-pricing), C-05a, C-16/G-12/AD-16, S-03, G-01, G-13, AD-01, AD-02/AD-02a, AD-05, AD-06a–h, AD-12 (Identity + Product). Dashboard cards for applications/policies/claims/assignments are labelled "coming soon" — no invented numbers. *Verified: 39 Vitest tests, tsc, eslint, prettier, build; Chrome walkthrough against natively-run Identity + Product (all three roles; admin create → configure → validation error → readiness → simulate → publish → activate → client sees product; simulated total matches hand calculation)*

### Phase 5 — AI Assistance Service and harness
- [ ] Model abstraction + Claude adapter + fake model (§7.3); harness pipeline (§7.5); prompts (§7.6); tools with user-JWT and allow-list (§7.7); context builder (§7.8); schemas (§7.9); output guard (§7.10); injection controls (§7.11); conversations + redaction (§7.12); evals (§7.13); DB (§7.14); AI-01…AI-41 (§7.15); UI panels — T-AI-01…17

### Phase 6 — Integration and verification
- [ ] Full stack run, T-E2E-01…10, T-SEC-01…06, T-FR-01…04, T-IDEM-01, T-CON-01; Sonar config

### Phase 7 — Handover
- [ ] README (setup, run, URLs, troubleshooting), final tree, per-service summary, executed-commands/test report, remaining work

## 5. Unresolved decisions and implementation impact

| ID | Impact on code | What I will do unless told otherwise |
|---|---|---|
| D-25 (approve DC-01…DC-09) | Tables/endpoints in 5 services depend on them | **Needs your approval** — implement as designed |
| D-01…D-04, D-27 product data | Seed data only (rule engine is generic) | Seed the labelled demo product "Demo Health Basic" |
| D-08 policy values, D-28 quote validity | Configuration per product version | Demo values: 12-month term, 30-day renewal window, 30-day quotes |
| D-10, D-30 claim checks/documents | Admin warnings only | Period check enforced; no mandatory claim documents |
| D-12 retention | Purge job values | Configurable env values with SDD placeholders |
| D-15 agent sees address | ID-32 fields | Address lines returned as `null` |
| D-24 extraction whitelist | AI settings seed | SDD placeholder whitelist |
| D-29 renewal edge cases | PC-05 errors | 422 `COVERAGE_NOT_AVAILABLE` / 409 `PRODUCT_INACTIVE` as specified |
| D-31, D-34, D-35, D-39 | Optional fields, UI copy | Optional licence, rating-factor questions only, placeholder declaration text, free-text reasons |
| D-23, D-38, D-43 | Production items | Not implemented; ClamAV hook interface present but disabled |
| All DEFAULT items | As stated in SDD §15 | Implemented as the SDD defaults |

No other conflicts were found between the SDD and this brief, except the folder-structure deviations above and phase ordering (this brief builds all backend services before the frontend; the SDD roadmap builds the frontend per service). I will follow this brief's order; the AI service is built in Phase 5 as the brief requires, which matches its SDD dependencies.

## 6. Environment constraints (this cloud workspace)

| Item | Status here | Consequence |
|---|---|---|
| Your local VS Code workspace | Not connected to this session | Code is built in this workspace as a git repository and handed over (GitHub push or download) |
| Docker daemon | Runs | – |
| Docker Hub image pulls | **Blocked** by the network allow-list | `docker compose` cannot be started here. Dockerfiles and Compose are written and statically checked; services are verified here by running them natively (Python, local PostgreSQL 16, Node). Full Compose start-up is verified on your machine (or here if `registry-1.docker.io` is added to allowed domains) |
| PostgreSQL 16 | Installed locally | Real migrations and DB tests run here |
| MinIO | Not downloadable | Tests use an S3-compatible local server (`moto` server, test-only dependency); production code uses the S3 API unchanged |
| Nginx | Not installed | Gateway config is written; routing tests run against it in Compose on your machine |
| Chrome | Installed | Playwright runs with the system Chrome (`channel: chrome`) |
| Anthropic API | Reachable, **no key** (and none should be shared here) | Harness fully tested with the fake model; live evaluations run on your machine with your key |
| SonarQube | Image not pullable | `sonar-project.properties` + docs; analysis runs on your machine |

## 7. First milestone (Phase 2 exit criteria)

1. Repo skeleton and `backend/shared` package with unit tests passing (pytest, ruff, mypy).
2. `infrastructure/database/init.sql` applied to local PostgreSQL 16; six databases and roles verified.
3. A minimal FastAPI app per service exposing `/health/live` and `/health/ready` using the shared package, started natively and checked with curl.
4. Gateway and Compose files written and validated with `docker compose config`.
5. Frontend skeleton builds (`npm run build`), lints, type-checks, and shows login + role layouts against a running Identity stub (health only).
6. Phase report: files, commands, results.

## Checkpoint — 2026-12-01 (resume here)

Done and verified: Phase 2 (foundation), Phase 3.1 (Identity), Phase 3.2 (Insurance Product).
First full Docker Compose start-up verified on the user's Windows machine (all 9 containers healthy, login works);
MinIO is behind the `storage` profile until a replacement image is chosen (official images were removed from Docker
Hub) — this must be settled before Application documents (Phase 3.4).

**Next task: Phase 3.3 — Agent Service (SDD §4)**: migration 0002 from §4.4; models + drift test; Identity internal
client via `ServiceTokenProvider`; access rules (§4.6); AG-01…AG-34, AG-AUD/STA; seed §4.7; tests T-AG-01…14.
Then Application (§5), Policy and Claims (§6).

Environment notes for this workspace: PostgreSQL 16 test server via `/home/claude/tools/pg_up.sh`
(`TEST_PG_ADMIN_URL=postgresql+asyncpg://postgres@/postgres?host=/tmp/pgt&port=5499`); Docker Hub pulls blocked.
