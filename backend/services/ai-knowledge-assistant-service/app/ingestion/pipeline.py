"""Ingestion runner: extract → clean → chunk → embed → store, one version at a time, in the background.

Version lifecycle: PENDING → PROCESSING → READY (becomes the document's current version; the previous current
version becomes SUPERSEDED and its chunks are deleted, so stale text can never be retrieved) or FAILED (with an
error code the admin can see; "Reprocess" retries it). Versions left PENDING/PROCESSING by a crash are resumed on
start-up. Processing is serialised (embedding is CPU-heavy) and has no automatic retry loop.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, update

from app.embeddings import Embedder, embedding_text
from app.ingestion.chunking import chunk_pages
from app.ingestion.extract import IngestionError, extract
from app.models import KbChunk, KbDocument, KbDocumentVersion
from insurance_shared.common import Database

log = logging.getLogger(__name__)


class FileStore:
    """Uploaded originals on a private volume, never served directly: <files_dir>/<document_id>/<version_id><ext>."""

    def __init__(self, root: str) -> None:
        self.root = Path(root)

    def path_for(self, document_id: UUID, version_id: UUID, file_name: str) -> str:
        return f"{document_id}/{version_id}{Path(file_name).suffix.lower()}"

    def write(self, relative: str, data: bytes) -> None:
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def read(self, relative: str) -> bytes:
        return (self.root / relative).read_bytes()

    def delete_document(self, document_id: UUID) -> None:
        folder = self.root / str(document_id)
        if folder.is_dir():
            for f in folder.iterdir():
                f.unlink(missing_ok=True)
            folder.rmdir()


class IngestionRunner:
    def __init__(self, db: Database, files: FileStore, embedder: Embedder, chunking: tuple[int, int, int]) -> None:
        self.db = db
        self.files = files
        self.embedder = embedder
        self.chunking = chunking
        self._lock = asyncio.Lock()
        self._tasks: set[asyncio.Task[Any]] = set()

    def schedule(self, version_id: UUID) -> None:
        self.track(self.process(version_id))

    def track(self, work: Coroutine[Any, Any, Any]) -> None:
        """Run ``work`` in the background and keep a reference so drain() can wait for it."""
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def drain(self) -> None:
        """Wait for scheduled work (tests and graceful shutdown)."""
        while self._tasks:
            batch = list(self._tasks)
            await asyncio.gather(*batch, return_exceptions=True)
            # Done-callbacks run on a later loop iteration; remove finished tasks here so this loop cannot spin.
            self._tasks.difference_update(t for t in batch if t.done())
            await asyncio.sleep(0)

    async def resume_unfinished(self) -> int:
        async with self.db.sessionmaker() as session:
            ids = list(
                await session.scalars(
                    select(KbDocumentVersion.id)
                    .where(KbDocumentVersion.status.in_(("PENDING", "PROCESSING")))
                    .order_by(KbDocumentVersion.created_at)
                )
            )
        for version_id in ids:
            self.schedule(version_id)
        return len(ids)

    async def process(self, version_id: UUID) -> None:
        async with self._lock:
            try:
                await self._process(version_id)
            except Exception:  # never let a background task die silently
                log.exception("Ingestion of version %s failed unexpectedly", version_id)
                await self._fail(version_id, "INTERNAL_ERROR", "Processing failed unexpectedly. Try Reprocess.")

    async def _process(self, version_id: UUID) -> None:
        async with self.db.sessionmaker() as session:
            version = await session.get(KbDocumentVersion, version_id)
            if version is None or version.status not in ("PENDING", "PROCESSING", "FAILED"):
                return
            document = await session.get(KbDocument, version.document_id)
            if document is None or document.status != "ACTIVE":
                return
            version.status = "PROCESSING"
            version.attempts += 1
            version.started_at = datetime.now(UTC)
            version.error_code = version.error_message = None
            await session.commit()
            title, storage_path, mime = document.title, version.storage_path, version.mime_type

        try:
            data = await asyncio.to_thread(self.files.read, storage_path)
            extracted = await asyncio.to_thread(extract, data, mime)
            target, overlap, minimum = self.chunking
            chunks = chunk_pages(extracted.pages, target, overlap, minimum)
            if not chunks:
                raise IngestionError("NO_TEXT", "The document contains no readable text.")
            texts = [embedding_text(title, c.section_title, c.content) for c in chunks]
            vectors = await asyncio.to_thread(self.embedder.embed_passages, texts)
        except IngestionError as exc:
            await self._fail(version_id, exc.code, exc.message)
            return
        except FileNotFoundError:
            await self._fail(version_id, "FILE_MISSING", "The stored file is missing. Upload the document again.")
            return

        async with self.db.sessionmaker() as session:
            version = await session.get(KbDocumentVersion, version_id, with_for_update=True)
            document = await session.get(KbDocument, version.document_id, with_for_update=True) if version else None
            if version is None or document is None or document.status != "ACTIVE":
                return
            await session.execute(delete(KbChunk).where(KbChunk.version_id == version_id))
            session.add_all(
                KbChunk(
                    document_id=document.id,
                    version_id=version_id,
                    chunk_index=c.index,
                    section_title=c.section_title,
                    page_from=c.page_from,
                    page_to=c.page_to,
                    content=c.content,
                    char_count=len(c.content),
                    embedding=vec,
                    embedding_model=self.embedder.name,
                )
                for c, vec in zip(chunks, vectors, strict=True)
            )
            version.status = "READY"
            version.page_count = extracted.page_count
            version.chunk_count = len(chunks)
            version.embedding_model = self.embedder.name
            version.processed_at = datetime.now(UTC)
            await self._promote(session, document, version)
            await session.commit()
        log.info("Ingested version %s: %d chunks with %s", version_id, len(chunks), self.embedder.name)

    @staticmethod
    async def _promote(session, document: KbDocument, version: KbDocumentVersion) -> None:  # type: ignore[no-untyped-def]
        """Make ``version`` current unless a newer version is already current (stale-content protection)."""
        if document.current_version_id and document.current_version_id != version.id:
            current = await session.get(KbDocumentVersion, document.current_version_id)
            if current is not None and current.version_no > version.version_no:
                version.status = "SUPERSEDED"
                await session.execute(delete(KbChunk).where(KbChunk.version_id == version.id))
                return
            if current is not None:
                current.status = "SUPERSEDED"
                await session.execute(delete(KbChunk).where(KbChunk.version_id == current.id))
        document.current_version_id = version.id
        document.version += 1

    async def _fail(self, version_id: UUID, code: str, message: str) -> None:
        async with self.db.sessionmaker() as session:
            await session.execute(
                update(KbDocumentVersion)
                .where(KbDocumentVersion.id == version_id)
                .values(status="FAILED", error_code=code, error_message=message[:500], processed_at=datetime.now(UTC))
            )
            await session.commit()
        log.warning("Ingestion of version %s failed: %s", version_id, code)

    async def reindex_all(self) -> int:
        """Re-embed every current chunk with the active model (after an embedding model change)."""
        async with self._lock, self.db.sessionmaker() as session:
            rows = (
                await session.execute(
                    select(KbChunk, KbDocument.title)
                    .join(KbDocument, KbDocument.current_version_id == KbChunk.version_id)
                    .where(KbDocument.status == "ACTIVE")
                    .order_by(KbChunk.id)
                )
            ).all()
            batch = 64
            for start in range(0, len(rows), batch):
                part = rows[start : start + batch]
                texts = [embedding_text(title, c.section_title, c.content) for c, title in part]
                vectors = await asyncio.to_thread(self.embedder.embed_passages, texts)
                for (chunk, _), vec in zip(part, vectors, strict=True):
                    chunk.embedding = vec
                    chunk.embedding_model = self.embedder.name
            await session.execute(
                update(KbDocumentVersion)
                .where(KbDocumentVersion.status == "READY")
                .values(embedding_model=self.embedder.name)
            )
            await session.commit()
            return len(rows)
