"""The RAG pipeline for one question:

  input guard → daily limit → retrieval (permission-filtered) → [no relevant text? → "not found", no LLM call]
  → [no API key? → extractive answer] → prompt (versioned, sources as untrusted data) → Claude (structured JSON)
  → output guard (schema, citations, number grounding, decision language) → [rejected? → extractive fallback]
  → store redacted telemetry → typed response with numbered citations.

The assistant only explains documents. It never calls other services' write APIs and never decides anything.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.embeddings import Embedder
from app.harness.guards import check_answer, clean_question, injection_flags, redact
from app.harness.llm import LlmClient, LlmUnavailable
from app.harness.prompts import ANSWER_SCHEMA, build_messages, label_sources, system_prompt
from app.models import KbQuery
from app.retrieval import RetrievedChunk, retrieve
from insurance_shared.common import ApiError

NOT_FOUND_TEXT = (
    "I couldn't find information about that in our documents. Try rephrasing your question, or contact your "
    "agent for help."
)
EXTRACTIVE_TEXT = "These passages from our documents look most relevant to your question:"
DISCLAIMER = "AI-generated from our documents. It is not advice or a decision about your application, policy or claim."


@dataclass
class AskOutcome:
    query_id: UUID
    outcome: str
    answer: str
    citations: list[dict[str, Any]]
    needs_human: bool
    flags: list[str] = field(default_factory=list)


def citation_json(number: int, chunk: RetrievedChunk) -> dict[str, Any]:
    excerpt = chunk.content if len(chunk.content) <= 320 else chunk.content[:317].rsplit(" ", 1)[0] + "…"
    return {
        "number": number,
        "chunk_id": str(chunk.chunk_id),
        "document_id": str(chunk.document_id),
        "document_title": chunk.document_title,
        "doc_type": chunk.doc_type,
        "section": chunk.section_title,
        "page": chunk.page_from,
        "excerpt": excerpt,
    }


def _renumber(answer: str, labels: list[str]) -> str:
    """[S3] → [1] in the order citations are listed, so users see 1, 2, 3."""
    for i, label in enumerate(labels, start=1):
        answer = answer.replace(f"[{label}]", f"[{i}]").replace(f"[{label.lower()}]", f"[{i}]")
    return answer


async def check_daily_limit(session: AsyncSession, user_id: UUID, limit: int) -> None:
    since = datetime.now(UTC) - timedelta(days=1)
    used = await session.scalar(
        select(func.count()).select_from(KbQuery).where(KbQuery.user_id == user_id, KbQuery.created_at >= since)
    )
    if (used or 0) >= limit:
        raise ApiError(429, "DAILY_LIMIT_REACHED", "You have reached today's question limit. Try again tomorrow.")


async def answer_question(
    session: AsyncSession,
    settings: Settings,
    embedder: Embedder,
    llm: LlmClient | None,
    *,
    user_id: UUID,
    role: str,
    question: str,
    history: list[dict[str, str]],
    product_id: UUID | None,
) -> AskOutcome:
    started = time.perf_counter()
    question = clean_question(question, settings.max_question_chars)
    flags = injection_flags(question)
    await check_daily_limit(session, user_id, settings.daily_question_limit)

    retrieval = await retrieve(
        session,
        embedder,
        question,
        role,
        product_id=product_id,
        top_k=settings.retrieval_top_k,
        candidates=settings.retrieval_candidates,
        min_similarity=settings.min_vector_similarity,
    )
    if embedder.degraded:
        flags.append("EMBEDDINGS_DEGRADED")

    model_name: str | None = None
    llm_ms = input_tokens = output_tokens = None
    needs_human = False
    citations: list[dict[str, Any]] = []

    if not retrieval.chunks:
        outcome, answer = "INSUFFICIENT_CONTEXT", NOT_FOUND_TEXT
    elif llm is None:
        outcome, answer = "EXTRACTIVE", EXTRACTIVE_TEXT
        citations = [citation_json(i, c) for i, c in enumerate(retrieval.chunks[:3], start=1)]
    else:
        sources = label_sources(retrieval.chunks, settings.max_context_chars)
        trimmed_history = [
            {"question": redact(t["question"])[:1000], "answer": t["answer"][:1500]} for t in history[-3:]
        ]
        try:
            result = await llm.generate(
                system_prompt(role, settings.rag_prompt_version),
                build_messages(question, sources, trimmed_history),
                ANSWER_SCHEMA,
            )
            model_name, llm_ms = result.model, result.elapsed_ms
            input_tokens, output_tokens = result.input_tokens, result.output_tokens
            guard = check_answer(result.data, sources, question)
            flags += guard.flags
        except LlmUnavailable:
            flags.append("LLM_UNAVAILABLE")
            guard = None
        if guard is None or guard.rejected:
            outcome, answer = "FALLBACK", EXTRACTIVE_TEXT
            citations = [citation_json(i, c) for i, c in enumerate(retrieval.chunks[:3], start=1)]
        elif guard.insufficient_context:
            outcome, answer, needs_human = "INSUFFICIENT_CONTEXT", guard.answer or NOT_FOUND_TEXT, guard.needs_human
        else:
            outcome, needs_human = "ANSWERED", guard.needs_human
            answer = _renumber(guard.answer, guard.cited_labels)
            citations = [citation_json(i, sources[label]) for i, label in enumerate(guard.cited_labels, start=1)]

    record = KbQuery(
        user_id=user_id,
        user_role=role,
        question_redacted=redact(question),
        product_id=product_id,
        outcome=outcome,
        answer=answer,
        citations=citations,
        retrieved_chunk_ids=[c.chunk_id for c in retrieval.chunks],
        top_score=retrieval.top_score,
        model=model_name,
        prompt_version=settings.rag_prompt_version if llm else None,
        embedding_model=retrieval.embedding_model,
        retrieval_ms=retrieval.elapsed_ms,
        llm_ms=llm_ms,
        total_ms=int((time.perf_counter() - started) * 1000),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        safety_flags=sorted(set(flags)),
        expires_at=datetime.now(UTC) + timedelta(days=settings.query_retention_days),
    )
    session.add(record)
    await session.flush()
    return AskOutcome(record.id, outcome, answer, citations, needs_human, sorted(set(flags)))
