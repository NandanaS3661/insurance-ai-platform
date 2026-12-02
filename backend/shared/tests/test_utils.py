"""Redaction, sorting, state machine."""

from __future__ import annotations

import pytest
from sqlalchemy import column

from insurance_shared.common import ApiError, StateMachine, Transition, parse_sort
from insurance_shared.logging.redaction import redact_text, scrub_mapping


def test_redaction_masks_personal_data() -> None:
    text = (
        "Call me on +91 98000 00003 or 9800000003, mail arjun@example.test, PAN ABCDE1234F, "
        "account 1234 5678 9012 3456, Bearer eyJhbGciOi.eyJzdWIiOi.c2ln"
    )
    out = redact_text(text)
    for secret in ("98000", "9800000003", "arjun@example.test", "ABCDE1234F", "9012", "eyJhbGciOi"):
        assert secret not in out
    assert "Call me on" in out


def test_redaction_keeps_ordinary_numbers() -> None:
    assert redact_text("Sum insured 500000 for 12 months") == "Sum insured 500000 for 12 months"


def test_scrub_mapping_drops_secrets() -> None:
    assert scrub_mapping({"email_domain": "x", "password": "p", "nested": {"refresh_token": "t", "a": 1}}) == {
        "email_domain": "x",
        "nested": {"a": 1},
    }


def test_parse_sort() -> None:
    allowed = {"created_at": column("created_at"), "email": column("email")}
    clauses = parse_sort("-created_at,email", allowed, "-created_at")
    assert [str(c) for c in clauses] == ["created_at DESC", "email ASC"]
    with pytest.raises(ApiError) as exc:
        parse_sort("password_hash", allowed, "-created_at")
    assert exc.value.status_code == 400 and exc.value.code == "INVALID_SORT_FIELD"


def test_state_machine() -> None:
    sm = StateMachine(
        "Application",
        [
            Transition.of("submit", ["DRAFT"], "SUBMITTED", ["CLIENT"]),
            Transition.of("withdraw", ["DRAFT", "SUBMITTED"], "WITHDRAWN", ["CLIENT"]),
            Transition.of("decide", ["AGENT_RECOMMENDED"], "APPROVED", ["ADMIN"]),
        ],
    )
    assert sm.check("submit", "DRAFT", "CLIENT").target == "SUBMITTED"
    with pytest.raises(ApiError) as wrong_state:
        sm.check("submit", "SUBMITTED", "CLIENT")
    assert wrong_state.value.status_code == 409 and wrong_state.value.code == "INVALID_STATUS_TRANSITION"
    with pytest.raises(ApiError) as wrong_actor:
        sm.check("decide", "AGENT_RECOMMENDED", "AGENT")
    assert wrong_actor.value.status_code == 403
    assert sm.allowed("DRAFT", "CLIENT") == ["submit", "withdraw"]
    assert sm.allowed("DRAFT", "ADMIN") == []


def test_every_module_imports_first_without_cycles() -> None:
    """Each module must import cleanly as the first import of a fresh interpreter (regression: circular import)."""
    import subprocess
    import sys

    modules = [
        "insurance_shared.security",
        "insurance_shared.security.deps",
        "insurance_shared.common",
        "insurance_shared.common.http_client",
        "insurance_shared.common.outbox",
        "insurance_shared.common.health",
        "insurance_shared.logging",
        "insurance_shared.schemas",
        "insurance_shared.testing",
    ]
    for module in modules:
        result = subprocess.run([sys.executable, "-c", f"import {module}"], capture_output=True, text=True, check=False)
        assert result.returncode == 0, f"{module}: {result.stderr[-300:]}"
