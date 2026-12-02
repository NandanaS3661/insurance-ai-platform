"""Accessors for objects created at start-up (stored on app.state by app.main)."""

from fastapi import Request

from app.config import Settings
from app.embeddings import Embedder
from app.harness.llm import LlmClient
from app.ingestion.pipeline import FileStore, IngestionRunner


def embedder(request: Request) -> Embedder:
    return request.app.state.embedder  # type: ignore[no-any-return]


def llm(request: Request) -> LlmClient | None:
    return request.app.state.llm  # type: ignore[no-any-return]


def ingestion(request: Request) -> IngestionRunner:
    return request.app.state.ingestion  # type: ignore[no-any-return]


def files(request: Request) -> FileStore:
    return request.app.state.files  # type: ignore[no-any-return]


def settings(request: Request) -> Settings:
    return request.app.state.settings  # type: ignore[no-any-return]
