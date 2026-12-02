# Insurance Platform — developer commands. Run `make help` for the list.
SHELL := /bin/bash
.DEFAULT_GOAL := help

VENV     ?= .venv
PY       := $(VENV)/bin/python
BIN      := $(VENV)/bin
SERVICES := identity-user-service insurance-product-service agent-service application-service policy-claims-service ai-assistance-service
ROOT_CFG := $(CURDIR)/pyproject.toml

# Tests create throw-away databases with the PostgreSQL superuser (compose publishes it on localhost:5432).
-include .env
export TEST_PG_ADMIN_URL ?= postgresql+asyncpg://$(POSTGRES_USER):$(POSTGRES_PASSWORD)@localhost:$(or $(POSTGRES_HOST_PORT),5432)/postgres

.PHONY: help
help: ## Show available commands
	@grep -hE '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- setup
.PHONY: install env keys
install: ## Create the Python venv and install backend + frontend dependencies
	test -d $(VENV) || python3 -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -r requirements-dev.txt
	cd frontend && npm ci

env: ## Create .env with random local secrets and the JWT signing key (never overwrites)
	infrastructure/scripts/generate-env.sh

keys: ## Create the JWT signing key in secrets/ if missing
	infrastructure/scripts/generate-jwt-key.sh

.PHONY: local-env
local-env: ## Write .local/env/<service>.env for running services natively (VS Code launch configs use these)
	infrastructure/scripts/write-local-env.sh

# ---------------------------------------------------------------- docker compose
.PHONY: up down logs ps
up: ## Build and start the full stack (http://localhost:8080)
	docker compose up -d --build

down: ## Stop the stack (data volumes are kept)
	docker compose down

logs: ## Follow logs of all containers
	docker compose logs -f --tail=100

ps: ## Show container status and health
	docker compose ps

.PHONY: seed
seed: ## Load synthetic demo data into the running stack (DATA_MODE=SYNTHETIC only)
	docker compose exec identity-user-service python -m app.seed

# ---------------------------------------------------------------- native (no Docker) database helpers
.PHONY: db-init migrate
db-init: ## Create the six databases and roles on the PostgreSQL in PGHOST/PGPORT/PGUSER (reads .env)
	set -a && source .env && set +a && infrastructure/database/init.sh

migrate: ## Run Alembic migrations for every service against PGHOST/PGPORT (reads .env)
	set -a && source .env && set +a && \
	for s in $(SERVICES); do \
	  db=$$(case $$s in identity-user-service) echo identity;; insurance-product-service) echo product;; \
	        agent-service) echo agent;; application-service) echo application;; \
	        policy-claims-service) echo policy_claims;; ai-assistance-service) echo ai;; esac); \
	  var=$$(echo $${db}_DB_MIGRATOR_PASSWORD | tr a-z A-Z); \
	  echo "== $$s"; \
	  (cd backend/services/$$s && MIGRATION_DATABASE_URL="postgresql+psycopg://$${db}_migrator:$${!var}@$${PGHOST:-localhost}:$${PGPORT:-$${POSTGRES_HOST_PORT:-5432}}/$${db}_db" \
	    $(CURDIR)/$(BIN)/alembic upgrade head) || exit 1; \
	done

# ---------------------------------------------------------------- quality (CI equivalent)
.PHONY: lint format format-check typecheck test test-shared test-services test-gateway test-frontend check
lint: ## Ruff + ESLint
	$(BIN)/ruff check .
	cd frontend && npm run lint

format: ## Apply Ruff + Prettier formatting
	$(BIN)/ruff format .
	cd frontend && npm run format

format-check: ## Verify formatting without changing files
	$(BIN)/ruff format --check .
	cd frontend && npm run format:check

typecheck: ## mypy (shared + every service) and tsc
	$(BIN)/mypy --config-file $(ROOT_CFG) backend/shared/insurance_shared
	@for s in $(SERVICES); do echo "== mypy $$s"; (cd backend/services/$$s && $(CURDIR)/$(BIN)/mypy --config-file $(ROOT_CFG) app) || exit 1; done
	cd frontend && npm run typecheck

test-shared: ## Shared package tests (needs PostgreSQL, see TEST_PG_ADMIN_URL)
	cd backend/shared && $(CURDIR)/$(PY) -m pytest -q

test-services: ## Each service's test suite, one process per service
	@for s in $(SERVICES); do echo "== pytest $$s"; (cd backend/services/$$s && $(CURDIR)/$(PY) -m pytest -q) || exit 1; done

test-gateway: ## Gateway routing tests (live tests run when GATEWAY_URL is set)
	$(PY) -m pytest -q backend/gateway/tests

test-frontend: ## Vitest unit/component tests
	cd frontend && npm test

test: test-shared test-services test-gateway test-frontend ## All automated tests

check: lint format-check typecheck test ## Everything CI runs

# ---------------------------------------------------------------- SonarQube (profile "quality")
.PHONY: sonar-up sonar
sonar-up: ## Start the SonarQube server on http://localhost:9000
	docker compose --profile quality up -d sonarqube

sonar: ## Run the scanner (set SONAR_TOKEN in .env first)
	docker compose --profile quality run --rm sonar-scanner
