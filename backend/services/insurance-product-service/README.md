# Insurance Product Service

Implements SDD §3 (`docs/design/DETAILED_DESIGN.md`). Service name: `product-service`; database: `product_db`
(roles `product_migrator` for migrations, `product_app` at runtime).

## Run locally (without Docker)

```bash
# from the repository root, after `make install` and `make db-init`
cd backend/services/insurance-product-service
export DATABASE_URL="postgresql+asyncpg://product_app:<password>@localhost:5432/product_db"
export MIGRATION_DATABASE_URL="postgresql+psycopg://product_migrator:<password>@localhost:5432/product_db"
alembic upgrade head
uvicorn app.main:create_app --factory --port 8002 --reload
```

Seed the demo product (DATA_MODE=SYNTHETIC only): `python -m app.seed`
(Docker: `docker compose exec insurance-product-service python -m app.seed`).

- Health: `http://localhost:8002/health/live`, `http://localhost:8002/health/ready`
- OpenAPI: `http://localhost:8002/docs`

## Tests

```bash
cd backend/services/insurance-product-service && python -m pytest
```

Tests create and drop their own temporary database (see `TEST_PG_ADMIN_URL` in the root README).

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Async URL for the `product_app` role |
| `MIGRATION_DATABASE_URL` | Sync URL for the `product_migrator` role (Alembic) |
| `JWKS_URL` | Identity public keys, e.g. `http://identity-user-service:8000/.well-known/jwks.json` |
| `LOG_LEVEL`, `ENVIRONMENT`, `DATA_MODE` | Common settings (see `.env.example`) |

## What is implemented

| Area | Endpoints / files |
|---|---|
| Catalogue | PR-01 list (public; admins see all statuses), PR-02 detail (rules only for ADMIN `?include=rules`), PR-03/04 versions |
| Pricing | PR-05 eligibility, PR-09 estimate (not stored), engine in `app/engine/` (§3.4–3.6, `Decimal`, half-up) |
| Quotes | PR-06 create (Idempotency-Key), PR-07 read (owner/ADMIN), PR-08 list |
| Admin | PR-10…PR-22: create, edit, status, new draft (copy with coverage-id remap), edit header and child lists, validate, simulate (+ compare), publish (retires previous, outbox `ProductVersionPublished`), soft delete; PR-AUD audit log; PR-STA stats |
| Internal | PR-30 quote, PR-31 accept (idempotent per reference), PR-32/PR-34 snapshots, PR-33 eligibility (scopes `products.quote`, `products.read`) |
| Database | `migrations/versions/0002_product_tables.py` (SDD §3.7 verbatim, immutability trigger) |

All rates and criteria in the seed are **demo placeholders** [PENDING D-02, D-03].
