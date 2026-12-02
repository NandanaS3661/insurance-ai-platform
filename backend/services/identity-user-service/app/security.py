"""Passwords (Argon2id), access/service JWTs and opaque refresh tokens (SDD §1.5.4, §12.1)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import string
import time
from typing import Any
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.keys import SigningKey
from insurance_shared.common import field_error, unprocessable

# SDD §12.1: memory 64 MiB, time cost 3, parallelism 4
_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)
# Used to make "unknown email" take as long as "wrong password" (T-ID-05).
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

PASSWORD_MIN, PASSWORD_MAX = 12, 128


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-effort verification; also burns time for unknown users (``password_hash=None``)."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def validate_password(password: str, email: str | None, field: str = "password") -> None:
    """Password policy (SDD ID-01): 12-128 chars and must not contain the email local-part."""
    issues = []
    if len(password) < PASSWORD_MIN:
        issues.append(field_error(field, f"must be at least {PASSWORD_MIN} characters"))
    elif len(password) > PASSWORD_MAX:
        issues.append(field_error(field, f"must be at most {PASSWORD_MAX} characters"))
    if email:
        local = email.split("@", 1)[0].lower()
        if len(local) >= 3 and local in password.lower():
            issues.append(field_error(field, "must not contain your email name"))
    if issues:
        raise unprocessable(details=issues)


def generate_temporary_password() -> str:
    """16 characters with upper, lower, digits and a symbol; satisfies the policy."""
    alphabet = string.ascii_letters + string.digits
    while True:
        core = "".join(secrets.choice(alphabet) for _ in range(14))
        pw = f"{core[:7]}-{core[7:]}{secrets.choice('!@#%*')}"
        if any(c.isupper() for c in pw) and any(c.islower() for c in pw) and any(c.isdigit() for c in pw):
            return pw


# ---- tokens -------------------------------------------------------------------------------------
def issue_access_token(
    key: SigningKey, *, user_id: UUID, role: str, issuer: str, audience: str, ttl_s: int, pwd_change: bool
) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": issuer,
        "aud": audience,
        "sub": str(user_id),
        "role": role,
        "jti": str(uuid4()),
        "iat": now,
        "exp": now + ttl_s,
        "typ": "access",
    }
    if pwd_change:
        claims["pwd_change"] = True  # IA-04
    return jwt.encode(claims, key.private_pem, algorithm="RS256", headers={"kid": key.kid})


def issue_service_token(
    key: SigningKey, *, client_id: str, scopes: list[str], issuer: str, audience: str, ttl_s: int
) -> str:
    now = int(time.time())
    claims = {
        "iss": issuer,
        "aud": audience,
        "sub": client_id,
        "role": "SERVICE",
        "scope": " ".join(sorted(scopes)),
        "jti": str(uuid4()),
        "iat": now,
        "exp": now + ttl_s,
        "typ": "service",
    }
    return jwt.encode(claims, key.private_pem, algorithm="RS256", headers={"kid": key.kid})


def new_refresh_token() -> tuple[str, str]:
    """Return ``(opaque_token, sha256_hex)``; only the hash is stored."""
    raw = secrets.token_urlsafe(32)  # 256 bits
    return raw, hash_refresh_token(raw)


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def hash_ip(ip: str | None, secret: str) -> str | None:
    if not ip:
        return None
    return hmac.new(secret.encode() or b"local", ip.encode(), hashlib.sha256).hexdigest()[:32]


def constant_time_equals(a: str, b: str) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())
