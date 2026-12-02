#!/usr/bin/env bash
# Writes .local/env/<service>.env with full connection URLs for running services natively (VS Code debugging,
# `uvicorn` from a terminal). Values come from .env; PostgreSQL is expected on localhost:5432 (docker compose
# publishes it there) unless PGHOST/PGPORT are set.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"
[[ -f .env ]] || { echo "Run 'make env' first"; exit 1; }
set -a; source .env; set +a
host="${PGHOST:-localhost}"; port="${PGPORT:-${POSTGRES_HOST_PORT:-5432}}"
mkdir -p .local/env

write() { # service db port extra...
  local svc="$1" db="$2" http_port="$3"; shift 3
  local up; up="$(echo "$db" | tr '[:lower:]' '[:upper:]')"
  local app_pw="${up}_DB_APP_PASSWORD" mig_pw="${up}_DB_MIGRATOR_PASSWORD"
  {
    echo "DATABASE_URL=postgresql+asyncpg://${db}_app:${!app_pw}@${host}:${port}/${db}_db"
    echo "MIGRATION_DATABASE_URL=postgresql+psycopg://${db}_migrator:${!mig_pw}@${host}:${port}/${db}_db"
    echo "JWKS_URL=http://localhost:8001/.well-known/jwks.json"
    echo "IDENTITY_INTERNAL_URL=http://localhost:8001"
    echo "LOG_LEVEL=${LOG_LEVEL:-INFO}"
    echo "HTTP_PORT=${http_port}"
    for kv in "$@"; do echo "$kv"; done
  } > ".local/env/${svc}.env"
  chmod 600 ".local/env/${svc}.env"
}

write identity-user-service identity 8001 "JWKS_URL=" "JWT_PRIVATE_KEY_FILE=$root/secrets/jwt_private_key.pem" \
  "IP_HASH_SECRET=${IDENTITY_IP_HASH_SECRET:-}" "DEMO_USER_PASSWORD=${DEMO_USER_PASSWORD:-}" \
  "AGENT_SERVICE_CLIENT_SECRET=$AGENT_SERVICE_CLIENT_SECRET" \
  "APPLICATION_SERVICE_CLIENT_SECRET=$APPLICATION_SERVICE_CLIENT_SECRET" \
  "POLICY_CLAIMS_SERVICE_CLIENT_SECRET=$POLICY_CLAIMS_SERVICE_CLIENT_SECRET"
write insurance-product-service product 8002
write agent-service agent 8003 "SERVICE_CLIENT_ID=agent-service" "SERVICE_CLIENT_SECRET=$AGENT_SERVICE_CLIENT_SECRET"
write application-service application 8004 "SERVICE_CLIENT_ID=application-service" \
  "SERVICE_CLIENT_SECRET=$APPLICATION_SERVICE_CLIENT_SECRET" \
  "PRODUCT_SERVICE_URL=http://localhost:8002" "AGENT_SERVICE_URL=http://localhost:8003" \
  "S3_ENDPOINT_URL=http://localhost:9002" "S3_PUBLIC_ENDPOINT_URL=http://localhost:9002" \
  "S3_ACCESS_KEY=$APPLICATION_DOCS_ACCESS_KEY" "S3_SECRET_KEY=$APPLICATION_DOCS_SECRET_KEY"
write policy-claims-service policy_claims 8005 "SERVICE_CLIENT_ID=policy-claims-service" \
  "SERVICE_CLIENT_SECRET=$POLICY_CLAIMS_SERVICE_CLIENT_SECRET" \
  "APPLICATION_SERVICE_URL=http://localhost:8004" "PRODUCT_SERVICE_URL=http://localhost:8002" \
  "AGENT_SERVICE_URL=http://localhost:8003" \
  "S3_ENDPOINT_URL=http://localhost:9002" "S3_PUBLIC_ENDPOINT_URL=http://localhost:9002" \
  "S3_ACCESS_KEY=$CLAIM_DOCS_ACCESS_KEY" "S3_SECRET_KEY=$CLAIM_DOCS_SECRET_KEY"
write ai-assistance-service ai 8006 "PRODUCT_SERVICE_URL=http://localhost:8002" \
  "APPLICATION_SERVICE_URL=http://localhost:8004" "POLICY_CLAIMS_SERVICE_URL=http://localhost:8005" \
  "ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY:-}"
echo "Wrote .local/env/*.env"
