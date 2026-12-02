# Application Service

Implements SDD §5 (`docs/design/DETAILED_DESIGN.md`). Service name: `application-service`; database: `application_db`
(roles `application_migrator` for migrations, `application_app` at runtime).

## Run locally (without Docker)

```bash
# from the repository root, after `make install` and `make db-init`
cd backend/services/application-service
export DATABASE_URL="postgresql+asyncpg://application_app:<password>@localhost:5432/application_db"
export MIGRATION_DATABASE_URL="postgresql+psycopg://application_migrator:<password>@localhost:5432/application_db"
alembic upgrade head
uvicorn app.main:create_app --factory --port 8004 --reload
```

- Health: `http://localhost:8004/health/live`, `http://localhost:8004/health/ready`
- OpenAPI: `http://localhost:8004/docs`

## Tests

```bash
cd backend/services/application-service && python -m pytest
```

Tests create and drop their own temporary database (see `TEST_PG_ADMIN_URL` in the root README).

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Async URL for the `application_app` role |
| `MIGRATION_DATABASE_URL` | Sync URL for the `application_migrator` role (Alembic) |
| `JWKS_URL` | Identity public keys, e.g. `http://identity-user-service:8000/.well-known/jwks.json` |
| `LOG_LEVEL`, `ENVIRONMENT`, `DATA_MODE` | Common settings (see `.env.example`) |
