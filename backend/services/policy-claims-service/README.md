# Policy and Claims Service

Implements SDD §6 (`docs/design/DETAILED_DESIGN.md`). Service name: `policy-claims-service`; database: `policy_claims_db`
(roles `policy_claims_migrator` for migrations, `policy_claims_app` at runtime).

## Run locally (without Docker)

```bash
# from the repository root, after `make install` and `make db-init`
cd backend/services/policy-claims-service
export DATABASE_URL="postgresql+asyncpg://policy_claims_app:<password>@localhost:5432/policy_claims_db"
export MIGRATION_DATABASE_URL="postgresql+psycopg://policy_claims_migrator:<password>@localhost:5432/policy_claims_db"
alembic upgrade head
uvicorn app.main:create_app --factory --port 8005 --reload
```

- Health: `http://localhost:8005/health/live`, `http://localhost:8005/health/ready`
- OpenAPI: `http://localhost:8005/docs`

## Tests

```bash
cd backend/services/policy-claims-service && python -m pytest
```

Tests create and drop their own temporary database (see `TEST_PG_ADMIN_URL` in the root README).

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Async URL for the `policy_claims_app` role |
| `MIGRATION_DATABASE_URL` | Sync URL for the `policy_claims_migrator` role (Alembic) |
| `JWKS_URL` | Identity public keys, e.g. `http://identity-user-service:8000/.well-known/jwks.json` |
| `LOG_LEVEL`, `ENVIRONMENT`, `DATA_MODE` | Common settings (see `.env.example`) |
