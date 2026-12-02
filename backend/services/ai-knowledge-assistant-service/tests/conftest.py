"""Test fixtures: a migrated + seeded knowledge database, apps with the hashing embedder and a scripted fake model."""

from __future__ import annotations

import asyncio
import tempfile
import time
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.embeddings import HashingEmbedder
from app.harness.llm import LlmResult, LlmUnavailable
from app.main import create_app
from app.seed import ADMIN_ID, seed
from insurance_shared.testing import TestKeys, alembic_upgrade, make_test_keys, temporary_database

SERVICE_DIR = Path(__file__).resolve().parents[1]
CLIENT_ID = "0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d03"
AGENT_ID = "0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d02"
USERS = {"ADMIN": str(ADMIN_ID), "AGENT": AGENT_ID, "CLIENT": CLIENT_ID}


class FakeLlm:
    """Scripted stand-in for Claude: ``reply`` builds the JSON answer from the labelled sources it was given."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.reply: Callable[[list[str], str], dict[str, Any]] = lambda labels, text: {
            "answer_markdown": f"Here is what the documents say [{labels[0]}].",
            "cited_sources": [labels[0]],
            "insufficient_context": False,
            "needs_human": False,
        }
        self.fail = False

    async def generate(self, system: str, messages: list[dict[str, Any]], schema: dict[str, Any]) -> LlmResult:
        self.calls.append({"system": system, "messages": messages, "schema": schema})
        if self.fail:
            raise LlmUnavailable("scripted failure")
        last = messages[-1]["content"]
        labels = [part.split('"')[0] for part in last.split('<source id="')[1:]]
        return LlmResult(self.reply(labels, last), "fake-model", 100, 50, 5)


@pytest.fixture(scope="session")
def keys() -> TestKeys:
    return make_test_keys()


@pytest.fixture(scope="session")
async def database() -> AsyncIterator[tuple[str, str]]:
    async with temporary_database("knowledge_test") as urls:
        alembic_upgrade(SERVICE_DIR, urls[1])
        yield urls


@pytest.fixture(scope="session")
def settings(database: tuple[str, str]) -> Settings:
    settings = Settings(  # type: ignore[call-arg]
        database_url=database[0], jwks_url=None, files_dir=tempfile.mkdtemp(prefix="kb-files-"), anthropic_api_key=None
    )
    asyncio.run(seed(settings, HashingEmbedder()))
    return settings


@pytest.fixture
def fake_llm() -> FakeLlm:
    return FakeLlm()


def _client(app: FastAPI, keys: TestKeys) -> Iterator[TestClient]:
    with TestClient(app) as c:
        app.state.jwt_verifier.set_static_jwks(keys.jwks)
        yield c


@pytest.fixture
def client(settings: Settings, keys: TestKeys, fake_llm: FakeLlm) -> Iterator[TestClient]:
    """App with the scripted model (generation enabled)."""
    yield from _client(create_app(settings, embedder=HashingEmbedder(), llm=fake_llm), keys)  # type: ignore[arg-type]


@pytest.fixture
def client_no_llm(settings: Settings, keys: TestKeys) -> Iterator[TestClient]:
    """App without an API key: extractive mode."""
    yield from _client(create_app(settings, embedder=HashingEmbedder()), keys)


@pytest.fixture
def as_role(keys: TestKeys) -> Callable[..., dict[str, str]]:
    def headers(role: str, sub: str | None = None) -> dict[str, str]:
        return {"Authorization": f"Bearer {keys.token(sub or USERS[role], role)}"}

    return headers


def wait_for_version(client: TestClient, headers: dict[str, str], document_id: str, timeout: float = 20) -> dict:
    """Poll KB-03 until the latest version leaves PENDING/PROCESSING (ingestion runs in the background)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        doc = client.get(f"/api/v1/knowledge/documents/{document_id}", headers=headers).json()
        if doc["latest_version"]["status"] not in ("PENDING", "PROCESSING"):
            return doc
        time.sleep(0.1)
    raise AssertionError("ingestion did not finish")
