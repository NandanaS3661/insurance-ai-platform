# AI Assistance Service

Implements SDD §7 (`docs/design/DETAILED_DESIGN.md`). Service name: `ai-service`; database: `ai_db`
(roles `ai_migrator` for migrations, `ai_app` at runtime).

## Run locally (without Docker)

```bash
# from the repository root, after `make install` and `make db-init`
cd backend/services/ai-assistance-service
export DATABASE_URL="postgresql+asyncpg://ai_app:<password>@localhost:5432/ai_db"
export MIGRATION_DATABASE_URL="postgresql+psycopg://ai_migrator:<password>@localhost:5432/ai_db"
alembic upgrade head
uvicorn app.main:create_app --factory --port 8006 --reload
```

- Health: `http://localhost:8006/health/live`, `http://localhost:8006/health/ready`
- OpenAPI: `http://localhost:8006/docs`

## Tests

```bash
cd backend/services/ai-assistance-service && python -m pytest
```

Tests create and drop their own temporary database (see `TEST_PG_ADMIN_URL` in the root README).

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Async URL for the `ai_app` role |
| `MIGRATION_DATABASE_URL` | Sync URL for the `ai_migrator` role (Alembic) |
| `JWKS_URL` | Identity public keys, e.g. `http://identity-user-service:8000/.well-known/jwks.json` |
| `LOG_LEVEL`, `ENVIRONMENT`, `DATA_MODE` | Common settings (see `.env.example`) |
