"""Masking of personal data before text is stored or logged (SDD §7.12, §12.6)."""

from __future__ import annotations

import re

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# International or 10+ digit phone numbers (allowing spaces/dashes between groups)
_PHONE = re.compile(r"(?<!\w)\+?\d(?:[\s-]?\d){9,14}(?!\w)")
# PAN-like identifiers (5 letters, 4 digits, 1 letter)
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
# Long digit runs such as account / national ID numbers (12+ digits, optional separators)
_LONG_DIGITS = re.compile(r"(?<!\w)\d(?:[\s-]?\d){11,}(?!\w)")
_BEARER = re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]+")
_JWT = re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")


def redact_text(text: str) -> str:
    """Return ``text`` with emails, phone numbers, ID-like numbers and tokens masked."""
    if not text:
        return text
    out = _BEARER.sub("Bearer [REDACTED_TOKEN]", text)
    out = _JWT.sub("[REDACTED_TOKEN]", out)
    out = _EMAIL.sub("[REDACTED_EMAIL]", out)
    out = _PAN.sub("[REDACTED_ID]", out)
    out = _LONG_DIGITS.sub("[REDACTED_NUMBER]", out)
    out = _PHONE.sub("[REDACTED_PHONE]", out)
    return out


SENSITIVE_KEYS = frozenset(
    {
        "password",
        "current_password",
        "new_password",
        "password_hash",
        "token",
        "access_token",
        "refresh_token",
        "client_secret",
        "secret",
        "authorization",
        "api_key",
        "temporary_password",
    }
)


def scrub_mapping(data: dict[str, object]) -> dict[str, object]:
    """Drop sensitive keys (recursively) from a mapping destined for logs or audit metadata."""
    clean: dict[str, object] = {}
    for key, value in data.items():
        if key.lower() in SENSITIVE_KEYS:
            continue
        if isinstance(value, dict):
            clean[key] = scrub_mapping(value)
        else:
            clean[key] = value
    return clean
