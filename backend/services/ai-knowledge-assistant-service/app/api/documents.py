"""Knowledge base management (ADMIN only): upload, list, update, new version, reprocess, archive, stats, re-index."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.config import Settings
from app.embeddings import Embedder
from app.harness.llm import LlmClient
from app.ingestion.extract import IngestionError, detect_mime
from app.ingestion.pipeline import FileStore, IngestionRunner
from app.models import KbChunk, KbDocument, KbDocumentVersion, KbQuery
from insurance_shared.common import (
    PageParams,
    conflict,
    field_error,
    get_session,
    not_found,
    page_params,
    page_response,
    paginate,
    record_audit,
    unprocessable,
)
from insurance_shared.security import Principal, require_roles

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge-base"])
admin_only = require_roles("ADMIN")

DocType = Literal[
    "PRODUCT_BROCHURE",
    "POLICY_WORDING",
    "CLAIMS_GUIDE",
    "UNDERWRITING_GUIDE",
    "APPLICATION_GUIDE",
    "FAQ",
    "SOP",
    "OTHER",
]
Audience = Literal["PUBLIC", "STAFF", "ADMIN"]


class DocumentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int
    title: str | None = Field(None, min_length=3, max_length=200)
    doc_type: DocType | None = None
    audience: Audience | None = None
    product_id: UUID | None = None


# ---- serialisers --------------------------------------------------------------------------------
def version_json(v: KbDocumentVersion) -> dict[str, Any]:
    return {
        "id": str(v.id),
        "version_no": v.version_no,
        "file_name": v.file_name,
        "mime_type": v.mime_type,
        "size_bytes": v.size_bytes,
        "status": v.status,
        "attempts": v.attempts,
        "error_code": v.error_code,
        "error_message": v.error_message,
        "page_count": v.page_count,
        "chunk_count": v.chunk_count,
        "embedding_model": v.embedding_model,
        "created_at": v.created_at.isoformat(),
        "processed_at": v.processed_at.isoformat() if v.processed_at else None,
    }


def document_json(
    d: KbDocument, latest: KbDocumentVersion | None, versions: list[KbDocumentVersion] | None = None
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(d.id),
        "title": d.title,
        "doc_type": d.doc_type,
        "audience": d.audience,
        "product_id": str(d.product_id) if d.product_id else None,
        "status": d.status,
        "current_version_id": str(d.current_version_id) if d.current_version_id else None,
        "latest_version": version_json(latest) if latest else None,
        "version": d.version,
        "created_at": d.created_at.isoformat(),
        "updated_at": d.updated_at.isoformat(),
    }
    if versions is not None:
        out["versions"] = [version_json(v) for v in versions]
    return out


async def _latest_versions(session: AsyncSession, ids: list[UUID]) -> dict[UUID, KbDocumentVersion]:
    if not ids:
        return {}
    rows = await session.scalars(
        select(KbDocumentVersion)
        .where(KbDocumentVersion.document_id.in_(ids))
        .order_by(KbDocumentVersion.document_id, KbDocumentVersion.version_no.desc())
    )
    latest: dict[UUID, KbDocumentVersion] = {}
    for v in rows:
        latest.setdefault(v.document_id, v)  # first row per document = highest version_no
    return latest


async def _read_upload(upload: UploadFile, settings: Settings) -> tuple[bytes, str]:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await upload.read(max_bytes + 1)
    try:
        mime = detect_mime(upload.filename or "", data, max_bytes)
    except IngestionError as exc:
        raise unprocessable(exc.code, exc.message, [field_error("file", exc.message)]) from exc
    return data, mime


async def _duplicate(session: AsyncSession, sha: str) -> KbDocumentVersion | None:
    return await session.scalar(
        select(KbDocumentVersion)
        .join(KbDocument, KbDocument.id == KbDocumentVersion.document_id)
        .where(
            KbDocumentVersion.sha256 == sha,
            KbDocument.status == "ACTIVE",
            KbDocumentVersion.status.in_(("PENDING", "PROCESSING", "READY")),
        )
        .limit(1)
    )


async def _add_version(
    session: AsyncSession, files: FileStore, document: KbDocument, data: bytes, mime: str, name: str, admin: Principal
) -> KbDocumentVersion:
    next_no = (
        await session.scalar(
            select(func.max(KbDocumentVersion.version_no)).where(KbDocumentVersion.document_id == document.id)
        )
        or 0
    ) + 1
    version_id = uuid4()
    path = files.path_for(document.id, version_id, name)
    files.write(path, data)
    version = KbDocumentVersion(
        id=version_id,
        document_id=document.id,
        version_no=next_no,
        file_name=name[:200],
        mime_type=mime,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_path=path,
        uploaded_by=admin.user_id,
    )
    session.add(version)
    await session.flush()
    return version


# ---- endpoints ----------------------------------------------------------------------------------
@router.post("/documents", status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=3, max_length=200),
    doc_type: DocType = Form(...),
    audience: Audience = Form(...),
    product_id: UUID | None = Form(None),
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(deps.settings),
    files: FileStore = Depends(deps.files),
    runner: IngestionRunner = Depends(deps.ingestion),
) -> JSONResponse:
    """KB-01 — upload a new document; processing continues in the background (poll KB-03)."""
    data, mime = await _read_upload(file, settings)
    duplicate = await _duplicate(session, hashlib.sha256(data).hexdigest())
    if duplicate:
        raise conflict(
            "DUPLICATE_DOCUMENT",
            "This exact file is already in the knowledge base.",
            [field_error("file", f"same content as document {duplicate.document_id}")],
        )
    document = KbDocument(
        title=title.strip(), doc_type=doc_type, audience=audience, product_id=product_id, created_by=admin.user_id
    )
    session.add(document)
    await session.flush()
    version = await _add_version(session, files, document, data, mime, file.filename or "document", admin)
    await record_audit(
        session,
        actor_id=admin.user_id,
        actor_role="ADMIN",
        action="KB_DOCUMENT_UPLOADED",
        entity_type="KB_DOCUMENT",
        entity_id=document.id,
        metadata={"title": document.title, "audience": audience, "doc_type": doc_type, "version_no": 1},
    )
    await session.commit()
    await session.refresh(document)
    runner.schedule(version.id)
    return JSONResponse(document_json(document, version), status_code=202)


@router.get("/documents", dependencies=[Depends(admin_only)])
async def list_documents(
    status_: Literal["ACTIVE", "ARCHIVED"] | None = Query("ACTIVE", alias="status"),
    audience: Audience | None = None,
    doc_type: DocType | None = None,
    q: str | None = Query(None, min_length=2, max_length=100),
    params: PageParams = Depends(page_params),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """KB-02 — list documents with their latest version's ingestion status."""
    stmt = select(KbDocument)
    if status_:
        stmt = stmt.where(KbDocument.status == status_)
    if audience:
        stmt = stmt.where(KbDocument.audience == audience)
    if doc_type:
        stmt = stmt.where(KbDocument.doc_type == doc_type)
    if q:
        stmt = stmt.where(func.lower(KbDocument.title).like(f"%{q.lower()}%"))
    stmt = stmt.order_by(KbDocument.updated_at.desc(), KbDocument.id)
    documents, total = await paginate(session, stmt, params)
    latest = await _latest_versions(session, [d.id for d in documents])
    return page_response([document_json(d, latest.get(d.id)) for d in documents], params, total)


@router.get("/documents/{document_id}", dependencies=[Depends(admin_only)])
async def get_document(document_id: UUID, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """KB-03 — one document with all its versions (ingestion status, errors, chunk counts)."""
    document = await session.get(KbDocument, document_id)
    if document is None:
        raise not_found("document")
    versions = list(
        await session.scalars(
            select(KbDocumentVersion)
            .where(KbDocumentVersion.document_id == document_id)
            .order_by(KbDocumentVersion.version_no.desc())
        )
    )
    return document_json(document, versions[0] if versions else None, versions)


@router.patch("/documents/{document_id}")
async def update_document(
    document_id: UUID,
    body: DocumentPatch,
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """KB-04 — change title, type, audience or product (takes effect for retrieval immediately)."""
    document = await session.get(KbDocument, document_id, with_for_update=True)
    if document is None or document.status != "ACTIVE":
        raise not_found("document")
    if document.version != body.version:
        raise conflict("VERSION_CONFLICT", "This document was changed by someone else. Reload and try again.")
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    changed = sorted(k for k, v in changes.items() if getattr(document, k) != v)
    for key in changed:
        setattr(document, key, changes[key])
    if changed:
        document.version += 1
        await record_audit(
            session,
            actor_id=admin.user_id,
            actor_role="ADMIN",
            action="KB_DOCUMENT_UPDATED",
            entity_type="KB_DOCUMENT",
            entity_id=document.id,
            metadata={"fields": changed, "audience": document.audience},
        )
    await session.commit()
    await session.refresh(document)
    latest = await _latest_versions(session, [document.id])
    return document_json(document, latest.get(document.id))


@router.post("/documents/{document_id}/versions", status_code=status.HTTP_202_ACCEPTED)
async def upload_version(
    document_id: UUID,
    file: UploadFile = File(...),
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(deps.settings),
    files: FileStore = Depends(deps.files),
    runner: IngestionRunner = Depends(deps.ingestion),
) -> JSONResponse:
    """KB-05 — upload a new version. The old version keeps answering until the new one is READY."""
    document = await session.get(KbDocument, document_id, with_for_update=True)
    if document is None or document.status != "ACTIVE":
        raise not_found("document")
    data, mime = await _read_upload(file, settings)
    duplicate = await _duplicate(session, hashlib.sha256(data).hexdigest())
    if duplicate:
        raise conflict("DUPLICATE_DOCUMENT", "This exact file is already in the knowledge base.")
    version = await _add_version(session, files, document, data, mime, file.filename or "document", admin)
    await record_audit(
        session,
        actor_id=admin.user_id,
        actor_role="ADMIN",
        action="KB_VERSION_UPLOADED",
        entity_type="KB_DOCUMENT",
        entity_id=document.id,
        metadata={"version_no": version.version_no},
    )
    await session.commit()
    runner.schedule(version.id)
    return JSONResponse(version_json(version), status_code=202)


@router.post("/documents/{document_id}/versions/{version_id}/reprocess", status_code=status.HTTP_202_ACCEPTED)
async def reprocess(
    document_id: UUID,
    version_id: UUID,
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
    runner: IngestionRunner = Depends(deps.ingestion),
) -> dict[str, Any]:
    """KB-06 — retry a FAILED version, or re-run the current READY version (e.g. after a chunking change)."""
    version = await session.scalar(
        select(KbDocumentVersion).where(
            KbDocumentVersion.id == version_id, KbDocumentVersion.document_id == document_id
        )
    )
    document = await session.get(KbDocument, document_id)
    if version is None or document is None or document.status != "ACTIVE":
        raise not_found("document_version", "Document version not found.")
    if version.status not in ("FAILED", "READY"):
        raise conflict("NOT_REPROCESSABLE", f"A {version.status.lower()} version cannot be reprocessed.")
    version.status = "PENDING"
    await record_audit(
        session,
        actor_id=admin.user_id,
        actor_role="ADMIN",
        action="KB_VERSION_REPROCESSED",
        entity_type="KB_DOCUMENT",
        entity_id=document_id,
        metadata={"version_no": version.version_no},
    )
    await session.commit()
    runner.schedule(version.id)
    return version_json(version)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_document(
    document_id: UUID,
    version: int = Query(...),
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
    files: FileStore = Depends(deps.files),
) -> Response:
    """KB-07 — archive: removed from retrieval at once; chunks and stored files are deleted, metadata kept."""
    document = await session.get(KbDocument, document_id, with_for_update=True)
    if document is None or document.status != "ACTIVE":
        raise not_found("document")
    if document.version != version:
        raise conflict("VERSION_CONFLICT", "This document was changed by someone else. Reload and try again.")
    document.status = "ARCHIVED"
    document.archived_at = datetime.now(UTC)
    document.version += 1
    await session.execute(delete(KbChunk).where(KbChunk.document_id == document_id))
    await record_audit(
        session,
        actor_id=admin.user_id,
        actor_role="ADMIN",
        action="KB_DOCUMENT_ARCHIVED",
        entity_type="KB_DOCUMENT",
        entity_id=document_id,
        metadata={"title": document.title},
    )
    await session.commit()
    files.delete_document(document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/stats", dependencies=[Depends(admin_only)])
async def stats(
    session: AsyncSession = Depends(get_session),
    embedder: Embedder = Depends(deps.embedder),
    llm: LlmClient | None = Depends(deps.llm),
    settings: Settings = Depends(deps.settings),
) -> dict[str, Any]:
    """KB-08 — monitoring: ingestion health, failed jobs, index freshness, answer outcomes and feedback."""
    versions = dict(
        (await session.execute(select(KbDocumentVersion.status, func.count()).group_by(KbDocumentVersion.status))).all()
    )
    failed = list(
        await session.scalars(
            select(KbDocumentVersion)
            .join(KbDocument, KbDocument.id == KbDocumentVersion.document_id)
            .where(KbDocumentVersion.status == "FAILED", KbDocument.status == "ACTIVE")
            .order_by(KbDocumentVersion.processed_at.desc())
            .limit(20)
        )
    )
    since = datetime.now(UTC) - timedelta(days=30)
    outcomes = dict(
        (
            await session.execute(
                select(KbQuery.outcome, func.count()).where(KbQuery.created_at >= since).group_by(KbQuery.outcome)
            )
        ).all()
    )
    feedback = dict(
        (
            await session.execute(
                select(KbQuery.feedback, func.count())
                .where(KbQuery.created_at >= since, KbQuery.feedback.is_not(None))
                .group_by(KbQuery.feedback)
            )
        ).all()
    )
    latency = (
        await session.execute(
            select(func.avg(KbQuery.total_ms), func.avg(KbQuery.retrieval_ms), func.avg(KbQuery.llm_ms)).where(
                KbQuery.created_at >= since
            )
        )
    ).one()
    stale = await session.scalar(
        select(func.count())
        .select_from(KbChunk)
        .where(or_(KbChunk.embedding_model.is_(None), KbChunk.embedding_model != embedder.name))
    )
    return {
        "documents_active": await session.scalar(
            select(func.count()).select_from(KbDocument).where(KbDocument.status == "ACTIVE")
        ),
        "chunks": await session.scalar(select(func.count()).select_from(KbChunk)),
        "versions_by_status": {s: int(versions.get(s, 0)) for s in ("PENDING", "PROCESSING", "READY", "FAILED")},
        "failed_versions": [{"document_id": str(v.document_id), **version_json(v)} for v in failed],
        "embedding": {"model": embedder.name, "degraded": embedder.degraded, "chunks_needing_reindex": stale or 0},
        "llm": {"configured": llm is not None, "model": settings.rag_llm_model if llm else None},
        "queries_last_30_days": {
            "by_outcome": {k: int(v) for k, v in outcomes.items()},
            "feedback": {"UP": int(feedback.get("UP", 0)), "DOWN": int(feedback.get("DOWN", 0))},
            "avg_total_ms": round(float(latency[0]), 1) if latency[0] is not None else None,
            "avg_retrieval_ms": round(float(latency[1]), 1) if latency[1] is not None else None,
            "avg_llm_ms": round(float(latency[2]), 1) if latency[2] is not None else None,
        },
    }


@router.get("/queries", dependencies=[Depends(admin_only)])
async def list_queries(
    outcome: Literal["ANSWERED", "INSUFFICIENT_CONTEXT", "EXTRACTIVE", "FALLBACK"] | None = None,
    feedback: Literal["UP", "DOWN"] | None = None,
    params: PageParams = Depends(page_params),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """KB-09 — recent questions (redacted) with outcome, latency, tokens, flags and feedback, for quality review."""
    stmt = select(KbQuery)
    if outcome:
        stmt = stmt.where(KbQuery.outcome == outcome)
    if feedback:
        stmt = stmt.where(KbQuery.feedback == feedback)
    rows, total = await paginate(session, stmt.order_by(KbQuery.created_at.desc()), params)
    items = [
        {
            "id": str(q.id),
            "created_at": q.created_at.isoformat(),
            "user_role": q.user_role,
            "question": q.question_redacted,
            "outcome": q.outcome,
            "citations": len(q.citations),
            "top_score": q.top_score,
            "model": q.model,
            "total_ms": q.total_ms,
            "retrieval_ms": q.retrieval_ms,
            "llm_ms": q.llm_ms,
            "input_tokens": q.input_tokens,
            "output_tokens": q.output_tokens,
            "safety_flags": q.safety_flags,
            "feedback": q.feedback,
        }
        for q in rows
    ]
    return page_response(items, params, total)


@router.post("/reindex", status_code=status.HTTP_202_ACCEPTED)
async def reindex(
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
    runner: IngestionRunner = Depends(deps.ingestion),
) -> dict[str, str]:
    """KB-10 — re-embed all current chunks with the active embedding model (runs in the background)."""
    await record_audit(
        session,
        actor_id=admin.user_id,
        actor_role="ADMIN",
        action="KB_REINDEX_STARTED",
        entity_type="KB_INDEX",
        metadata={"embedding_model": runner.embedder.name},
    )
    await session.commit()
    runner.track(runner.reindex_all())
    return {"status": "STARTED", "embedding_model": runner.embedder.name}
