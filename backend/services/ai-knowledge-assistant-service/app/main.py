"""AI Knowledge Assistant Service (RAG) — application factory.

Run with: ``uvicorn app.main:create_app --factory``. Start-up loads the embedding model, the Claude client (if an
API key is configured) and the ingestion runner, resumes unfinished ingestion and purges expired Q&A records.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime

from fastapi import FastAPI, Request
from sqlalchemy import delete

from app.api import ask, documents
from app.config import Settings
from app.embeddings import Embedder, build_embedder
from app.harness.llm import LlmClient, build_llm
from app.ingestion.pipeline import FileStore, IngestionRunner
from app.models import KbQuery
from insurance_shared.common import ApiError, Database, audit_router, create_service_app

log = logging.getLogger(__name__)
PURGE_INTERVAL_S = 6 * 3600


async def purge_expired_queries(db: Database) -> int:
    async with db.sessionmaker() as session:
        result = await session.execute(delete(KbQuery).where(KbQuery.expires_at < datetime.now(UTC)))
        await session.commit()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]


def create_app(
    settings: Settings | None = None, *, embedder: Embedder | None = None, llm: LlmClient | None = None
) -> FastAPI:
    """``embedder`` / ``llm`` can be injected (tests use the hashing embedder and a scripted fake model)."""
    settings = settings or Settings()

    async def start(app: FastAPI) -> None:
        app.state.embedder = embedder or await asyncio.to_thread(
            build_embedder, settings.embedding_provider, settings.embedding_model_name, settings.embedding_cache_dir
        )
        app.state.llm = llm if llm is not None else build_llm(settings)
        app.state.files = FileStore(settings.files_dir)
        app.state.ingestion = IngestionRunner(
            app.state.db,
            app.state.files,
            app.state.embedder,
            (settings.chunk_target_chars, settings.chunk_overlap_chars, settings.chunk_min_chars),
        )
        resumed = await app.state.ingestion.resume_unfinished()
        purged = await purge_expired_queries(app.state.db)
        log.info(
            "Knowledge assistant ready: embedder=%s degraded=%s llm=%s resumed=%d purged=%d",
            app.state.embedder.name,
            app.state.embedder.degraded,
            "configured" if app.state.llm else "extractive-only",
            resumed,
            purged,
        )
        app.state.purge_task = asyncio.create_task(_purge_loop(app.state.db))

    async def stop(app: FastAPI) -> None:
        task = getattr(app.state, "purge_task", None)
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if getattr(app.state, "ingestion", None):
            await app.state.ingestion.drain()

    async def embedding_check(request: Request) -> None:
        if getattr(request.app.state, "embedder", None) is None:
            raise ApiError(503, "NOT_READY", "Embedding model is loading")

    return create_service_app(
        settings,
        title="AI Knowledge Assistant Service",
        routers=[audit_router("/api/v1/knowledge"), ask.router, documents.router],
        extra_checks={"embeddings": embedding_check},
        on_startup=[start],
        on_shutdown=[stop],
    )


async def _purge_loop(db: Database) -> None:
    while True:
        await asyncio.sleep(PURGE_INTERVAL_S)
        try:
            await purge_expired_queries(db)
        except Exception:  # keep the loop alive; the next run retries
            log.exception("Purging expired knowledge queries failed")
