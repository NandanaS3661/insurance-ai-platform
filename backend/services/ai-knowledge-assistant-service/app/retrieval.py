"""Hybrid retrieval: vector similarity (pgvector, cosine) + PostgreSQL full-text search, fused with Reciprocal Rank
Fusion. Access control is applied INSIDE the SQL, so text a user may not see never leaves the database:

* audience by role — CLIENT: PUBLIC; AGENT: PUBLIC + STAFF; ADMIN: everything
* only ACTIVE documents and only each document's current version (no stale or superseded text)
* only vectors made by the active embedding model
* optional product filter: that product's documents + general (product-less) documents
"""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import TextClause, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.embeddings import Embedder

ROLE_AUDIENCES: dict[str, list[str]] = {
    "CLIENT": ["PUBLIC"],
    "AGENT": ["PUBLIC", "STAFF"],
    "ADMIN": ["PUBLIC", "STAFF", "ADMIN"],
}
RRF_K = 60
KEYWORD_MIN_COVERAGE = 0.6  # share of the question's keywords a passage must contain to count on keywords alone


@dataclass
class RetrievedChunk:
    chunk_id: UUID
    document_id: UUID
    document_title: str
    doc_type: str
    audience: str
    section_title: str | None
    page_from: int | None
    page_to: int | None
    content: str
    vector_score: float | None
    keyword_score: float | None
    fused_score: float


@dataclass
class RetrievalResult:
    chunks: list[RetrievedChunk]  # relevant chunks only, best first
    candidates: int
    top_score: float | None
    elapsed_ms: int
    embedding_model: str


_FILTER = """
  d.status = 'ACTIVE'
  AND d.audience = ANY(CAST(:audiences AS text[]))
  AND (CAST(:product_id AS uuid) IS NULL OR d.product_id IS NULL OR d.product_id = CAST(:product_id AS uuid))
"""

# Only internal constants are interpolated (the filter text); all values are bound parameters.
_VECTOR_SQL = text(f"""
SELECT c.id, 1 - (c.embedding <=> CAST(:query_vec AS vector)) AS score
FROM kb_chunks c JOIN kb_documents d ON d.current_version_id = c.version_id
WHERE {_FILTER} AND c.embedding_model = :model
ORDER BY c.embedding <=> CAST(:query_vec AS vector)
LIMIT :limit
""")  # noqa: S608

_LEXEMES_SQL = text("SELECT plainto_tsquery('english', :question)::text")
MAX_LEXEMES = 12


def _keyword_sql(n: int) -> TextClause:
    """OR-semantics keyword search ranked by ts_rank (section titles weigh more), plus how many of the question's
    distinct keywords each passage contains — natural questions rarely contain every term of the answer passage."""
    any_query = " || ".join(f"CAST(:l{i} AS tsquery)" for i in range(n))
    matched = " + ".join(f"(c.content_tsv @@ CAST(:l{i} AS tsquery))::int" for i in range(n))
    # Only generated placeholder names (:l0, :l1, …) are interpolated; lexemes are bound parameters.
    return text(f"""
SELECT c.id, ts_rank(c.content_tsv, ({any_query}), 32) AS score, ({matched}) AS matched
FROM kb_chunks c JOIN kb_documents d ON d.current_version_id = c.version_id
WHERE {_FILTER} AND c.content_tsv @@ ({any_query})
ORDER BY score DESC
LIMIT :limit
""")  # noqa: S608


_DETAIL_SQL = text("""
SELECT c.id, c.document_id, d.title, d.doc_type, d.audience, c.section_title, c.page_from, c.page_to, c.content
FROM kb_chunks c JOIN kb_documents d ON d.id = c.document_id
WHERE c.id = ANY(CAST(:ids AS uuid[]))
""")


async def retrieve(
    session: AsyncSession,
    embedder: Embedder,
    question: str,
    role: str,
    *,
    product_id: UUID | None = None,
    top_k: int = 6,
    candidates: int = 20,
    min_similarity: float | None = None,
) -> RetrievalResult:
    started = time.perf_counter()
    audiences = ROLE_AUDIENCES[role]
    threshold = embedder.default_min_similarity if min_similarity is None else min_similarity
    params = {"audiences": audiences, "product_id": str(product_id) if product_id else None, "limit": candidates}

    query_vec = embedder.embed_query(question)
    await session.execute(text("SET LOCAL hnsw.ef_search = 100"))
    vector_rows = (
        await session.execute(_VECTOR_SQL, {**params, "query_vec": _vec_literal(query_vec), "model": embedder.name})
    ).all()
    raw_lexemes = (await session.execute(_LEXEMES_SQL, {"question": question})).scalar_one() or ""
    lexemes = list(dict.fromkeys(re.findall(r"'([^']+)'", raw_lexemes)))[:MAX_LEXEMES]
    keyword_rows: list[Any] = []
    if lexemes:
        lexeme_params = {f"l{i}": "'" + lex.replace("'", "") + "'" for i, lex in enumerate(lexemes)}
        keyword_rows = list((await session.execute(_keyword_sql(len(lexemes)), {**params, **lexeme_params})).all())
    needed = len(lexemes) if len(lexemes) <= 1 else max(2, math.ceil(KEYWORD_MIN_COVERAGE * len(lexemes)))
    keyword_hits = {row[0] for row in keyword_rows if row[2] >= needed}
    keyword_any = {row[0] for row in keyword_rows}

    vector_scores = {row[0]: float(row[1]) for row in vector_rows}
    keyword_scores = {row[0]: float(row[1]) for row in keyword_rows}
    fused: dict[UUID, float] = {}
    for rank, row in enumerate(vector_rows):
        fused[row[0]] = fused.get(row[0], 0.0) + 1 / (RRF_K + rank + 1)
    for rank, row in enumerate(keyword_rows):
        fused[row[0]] = fused.get(row[0], 0.0) + 1 / (RRF_K + rank + 1)

    def is_relevant(chunk_id: UUID) -> bool:
        if chunk_id in keyword_hits:
            return True
        if vector_scores.get(chunk_id, -1.0) < threshold:
            return False
        return chunk_id in keyword_any or not embedder.requires_keyword_overlap

    ranked = sorted(fused, key=lambda cid: fused[cid], reverse=True)
    chosen = [cid for cid in ranked if is_relevant(cid)][:top_k]
    details = {}
    if chosen:
        for row in (await session.execute(_DETAIL_SQL, {"ids": [str(c) for c in chosen]})).all():
            details[row[0]] = row
    chunks = []
    for cid in chosen:
        row = details[cid]
        chunks.append(
            RetrievedChunk(
                chunk_id=cid,
                document_id=row[1],
                document_title=row[2],
                doc_type=row[3],
                audience=row[4],
                section_title=row[5],
                page_from=row[6],
                page_to=row[7],
                content=row[8],
                vector_score=vector_scores.get(cid),
                keyword_score=keyword_scores.get(cid),
                fused_score=fused[cid],
            )
        )
    top = max(vector_scores.values(), default=None)
    return RetrievalResult(
        chunks=chunks,
        candidates=len(fused),
        top_score=top,
        elapsed_ms=int((time.perf_counter() - started) * 1000),
        embedding_model=embedder.name,
    )


def _vec_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"
