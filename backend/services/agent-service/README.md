# Agent Service

Implements SDD §4 (`docs/design/DETAILED_DESIGN.md`). Service name: `agent-service`; database: `agent_db`
(roles `agent_migrator` for migrations, `agent_app` at runtime).

## Run locally (without Docker)

```bash
# from the repository root, after `make install` and `make db-init`
cd backend/services/agent-service
export DATABASE_URL="postgresql+asyncpg://agent_app:<password>@localhost:5432/agent_db"
export MIGRATION_DATABASE_URL="postgresql+psycopg://agent_migrator:<password>@localhost:5432/agent_db"
alembic upgrade head
uvicorn app.main:create_app --factory --port 8003 --reload
```

- Health: `http://localhost:8003/health/live`, `http://localhost:8003/health/ready`
- OpenAPI: `http://localhost:8003/docs`

## Tests

```bash
cd backend/services/agent-service && python -m pytest
```

Tests create and drop their own temporary database (see `TEST_PG_ADMIN_URL` in the root README).

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Async URL for the `agent_app` role |
| `MIGRATION_DATABASE_URL` | Sync URL for the `agent_migrator` role (Alembic) |
| `JWKS_URL` | Identity public keys, e.g. `http://identity-user-service:8000/.well-known/jwks.json` |
| `LOG_LEVEL`, `ENVIRONMENT`, `DATA_MODE` | Common settings (see `.env.example`) |
