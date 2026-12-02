"""User-facing endpoints: ask, feedback, suggested questions, view a cited source, and retrieval testing."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.config import Settings
from app.embeddings import Embedder
from app.harness.answer import DISCLAIMER, answer_question
from app.harness.llm import LlmClient
from app.models import KbQuery
from app.retrieval import ROLE_AUDIENCES, retrieve
from insurance_shared.common import get_session, not_found
from insurance_shared.security import ALL_USERS, Principal, require_roles

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge-assistant"])
any_user = require_roles(*ALL_USERS)

SUGGESTIONS: dict[str, list[str]] = {
    "CLIENT": [
        "What does Demo Health Basic cover?",
        "Is there a waiting period before I can claim?",
        "Which documents do I need to apply?",
        "How do I make a claim?",
        "What is not covered by my policy?",
    ],
    "AGENT": [
        "What are the age limits for Demo Health Basic?",
        "How should I handle an applicant who uses tobacco?",
        "Which documents must be verified before submission?",
        "What are the claim submission timelines?",
    ],
    "ADMIN": [
        "What is the claims review procedure?",
        "When must a claim be escalated?",
        "What are the underwriting guidelines for tobacco users?",
    ],
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Turn(Strict):
    question: str = Field(max_length=2000)
    answer: str = Field(max_length=6000)


class AskRequest(Strict):
    question: str = Field(min_length=1, max_length=2000)
    history: list[Turn] = Field(default_factory=list, max_length=6)
    product_id: UUID | None = None


class FeedbackRequest(Strict):
    rating: Literal["UP", "DOWN"]
    comment: str | None = Field(None, max_length=500)


class SearchRequest(Strict):
    query: str = Field(min_length=3, max_length=500)
    as_role: Literal["CLIENT", "AGENT", "ADMIN"] | None = None
    product_id: UUID | None = None


@router.post("/ask")
async def ask(
    body: AskRequest,
    principal: Principal = Depends(any_user),
    session: AsyncSession = Depends(get_session),
    embedder: Embedder = Depends(deps.embedder),
    llm: LlmClient | None = Depends(deps.llm),
    settings: Settings = Depends(deps.settings),
) -> dict[str, Any]:
    """KA-01 — answer a question from the knowledge base, with numbered citations."""
    result = await answer_question(
        session,
        settings,
        embedder,
        llm,
        user_id=principal.user_id,
        role=principal.role,
        question=body.question,
        history=[t.model_dump() for t in body.history],
        product_id=body.product_id,
    )
    await session.commit()
    return {
        "query_id": str(result.query_id),
        "outcome": result.outcome,
        "answer_markdown": result.answer,
        "citations": result.citations,
        "needs_human": result.needs_human,
        "disclaimer": DISCLAIMER,
    }


@router.post("/queries/{query_id}/feedback", status_code=status.HTTP_204_NO_CONTENT)
async def feedback(
    query_id: UUID,
    body: FeedbackRequest,
    principal: Principal = Depends(any_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """KA-02 — thumbs up/down on an answer (only by the person who asked)."""
    query = await session.scalar(select(KbQuery).where(KbQuery.id == query_id, KbQuery.user_id == principal.user_id))
    if query is None:
        raise not_found("query", "Answer not found.")
    query.feedback = body.rating
    query.feedback_comment = body.comment
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/suggestions")
async def suggestions(principal: Principal = Depends(any_user)) -> dict[str, list[str]]:
    """KA-03 — example questions for the chat's empty state."""
    return {"items": SUGGESTIONS[principal.role]}


@router.get("/chunks/{chunk_id}")
async def get_chunk(
    chunk_id: UUID, principal: Principal = Depends(any_user), session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    """KA-04 — the full text of a cited passage, if the user may see it (same rules as retrieval)."""
    row = (
        await session.execute(
            text("""
                SELECT c.id, c.document_id, d.title, d.doc_type, c.section_title, c.page_from, c.page_to, c.content
                FROM kb_chunks c JOIN kb_documents d ON d.current_version_id = c.version_id
                WHERE c.id = :id AND d.status = 'ACTIVE' AND d.audience = ANY(CAST(:aud AS text[]))
            """),
            {"id": str(chunk_id), "aud": ROLE_AUDIENCES[principal.role]},
        )
    ).first()
    if row is None:
        raise not_found("source", "Source not found.")
    return {
        "chunk_id": str(row[0]),
        "document_id": str(row[1]),
        "document_title": row[2],
        "doc_type": row[3],
        "section": row[4],
        "page_from": row[5],
        "page_to": row[6],
        "content": row[7],
    }


@router.post("/search")
async def search(
    body: SearchRequest,
    principal: Principal = Depends(require_roles("AGENT", "ADMIN")),
    session: AsyncSession = Depends(get_session),
    embedder: Embedder = Depends(deps.embedder),
    settings: Settings = Depends(deps.settings),
) -> dict[str, Any]:
    """KA-05 — retrieval only (no LLM): ranked passages with scores, for staff and for retrieval evaluation.

    Admins may preview what another role would retrieve (``as_role``); agents always search as AGENT.
    """
    role = body.as_role if principal.role == "ADMIN" and body.as_role else principal.role
    result = await retrieve(
        session,
        embedder,
        body.query,
        role,
        product_id=body.product_id,
        top_k=settings.retrieval_top_k,
        candidates=settings.retrieval_candidates,
        min_similarity=settings.min_vector_similarity,
    )
    return {
        "as_role": role,
        "embedding_model": result.embedding_model,
        "elapsed_ms": result.elapsed_ms,
        "items": [
            {
                "chunk_id": str(c.chunk_id),
                "document_id": str(c.document_id),
                "document_title": c.document_title,
                "audience": c.audience,
                "section": c.section_title,
                "page": c.page_from,
                "vector_score": round(c.vector_score, 4) if c.vector_score is not None else None,
                "keyword_score": round(c.keyword_score, 4) if c.keyword_score is not None else None,
                "excerpt": c.content[:400],
            }
            for c in result.chunks
        ],
    }
