#!/usr/bin/env bash
# Creates the six service databases and roles (SDD §1.6, §12.9).
# Used automatically by the postgres container (docker-entrypoint-initdb.d) and by `make db-init`.
# Passwords come from environment variables; nothing secret is stored in this repository.
set -euo pipefail

here="${DB_INIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"

require() {
  local name="$1"
  if [[ -z "${!name:-}" ]]; then
    echo "init.sh: environment variable $name is required" >&2
    exit 1
  fi
}

vars=()
for svc in IDENTITY PRODUCT AGENT APPLICATION POLICY_CLAIMS AI; do
  lower="$(echo "$svc" | tr '[:upper:]' '[:lower:]')"
  require "${svc}_DB_MIGRATOR_PASSWORD"
  require "${svc}_DB_APP_PASSWORD"
  m="${svc}_DB_MIGRATOR_PASSWORD"; a="${svc}_DB_APP_PASSWORD"
  vars+=(-v "${lower}_migrator_pw=${!m}" -v "${lower}_app_pw=${!a}")
done

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" --dbname "${POSTGRES_DB:-postgres}" \
  "${vars[@]}" -f "$here/init.sql"

echo "init.sh: six databases and roles are ready"
