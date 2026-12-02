#!/usr/bin/env bash
# Creates .env from .env.example, replacing every CHANGE_ME placeholder with a random value, and generates the
# JWT signing key. Safe to re-run: an existing .env is never overwritten.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"

if [[ -f .env ]]; then
  echo ".env already exists — leaving it unchanged"
else
  python3 - <<'PY'
import base64
import re
import secrets
from pathlib import Path

text = Path(".env.example").read_text()

def repl(match: re.Match[str]) -> str:
    key = match.group(1)
    if key == "MINIO_KMS_SECRET_KEY":
        return f"{key}=platform-key:{base64.b64encode(secrets.token_bytes(32)).decode()}"
    if key.endswith("_ACCESS_KEY"):
        return f"{key}={key.lower().replace('_', '-')[:16]}-{secrets.token_hex(4)}"
    return f"{key}={secrets.token_urlsafe(24)}"

text = re.sub(r"^([A-Z0-9_]+)=CHANGE_ME\S*$", repl, text, flags=re.M)
Path(".env").write_text(text)
print("Created .env with random local secrets")
PY
  chmod 600 .env
fi

infrastructure/scripts/generate-jwt-key.sh
