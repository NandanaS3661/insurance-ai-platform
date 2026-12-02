# Identity and User Service

Implements SDD §2 (`docs/design/DETAILED_DESIGN.md`). Service name: `identity-service`; database: `identity_db`
(roles `identity_migrator` for migrations, `identity_app` at runtime).

## Run locally (without Docker)

```bash
# from the repository root, after `make install` and `make db-init`
cd backend/services/identity-user-service
export DATABASE_URL="postgresql+asyncpg://identity_app:<password>@localhost:5432/identity_db"
export MIGRATION_DATABASE_URL="postgresql+psycopg://identity_migrator:<password>@localhost:5432/identity_db"
alembic upgrade head
uvicorn app.main:create_app --factory --port 8001 --reload
```

- Health: `http://localhost:8001/health/live`, `http://localhost:8001/health/ready`
- OpenAPI: `http://localhost:8001/docs`

## Tests

```bash
cd backend/services/identity-user-service && python -m pytest
```

Tests create and drop their own temporary database (see `TEST_PG_ADMIN_URL` in the root README).

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Async URL for the `identity_app` role |
| `MIGRATION_DATABASE_URL` | Sync URL for the `identity_migrator` role (Alembic) |
| `JWKS_URL` | Identity public keys, e.g. `http://identity-user-service:8000/.well-known/jwks.json` |
| `LOG_LEVEL`, `ENVIRONMENT`, `DATA_MODE` | Common settings (see `.env.example`) |
