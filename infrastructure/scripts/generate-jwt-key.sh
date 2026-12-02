#!/usr/bin/env bash
# Generates the Identity service's RS256 signing key (SDD §12.1) into secrets/ (git-ignored).
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
out="${1:-$root/secrets/jwt_private_key.pem}"
mkdir -p "$(dirname "$out")"
if [[ -f "$out" ]]; then
  echo "Key already exists at $out (delete it to rotate)"; exit 0
fi
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$out" 2>/dev/null
chmod 600 "$out"
echo "Created $out"
