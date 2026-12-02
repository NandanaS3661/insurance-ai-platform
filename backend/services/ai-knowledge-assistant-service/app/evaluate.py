"""Retrieval evaluation: hit rate, MRR and access-control leakage on evals/retrieval_cases.jsonl.

Usage (against the running service's database): ``python -m app.evaluate``. Each case names the document and
section that should be retrieved for a role, documents that must never be retrieved for that role, or that nothing
should be retrieved. Run it after changing chunking, embeddings, thresholds or the documents themselves.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import Settings
from app.embeddings import Embedder, build_embedder
from app.retrieval import retrieve
from insurance_shared.common import Database

CASES = Path(__file__).resolve().parents[1] / "evals" / "retrieval_cases.jsonl"


@dataclass
class Report:
    cases: int = 0
    hits: int = 0
    section_hits: int = 0
    reciprocal_ranks: float = 0.0
    leaks: list[str] = field(default_factory=list)
    false_positives: list[str] = field(default_factory=list)
    misses: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        n = max(self.cases, 1)
        return {
            "relevance_cases": self.cases,
            "hit_rate_at_k": round(self.hits / n, 3),
            "section_hit_rate_at_k": round(self.section_hits / n, 3),
            "mrr": round(self.reciprocal_ranks / n, 3),
            "leaks": self.leaks,
            "false_positives": self.false_positives,
            "misses": self.misses,
        }


async def evaluate(db: Database, embedder: Embedder, settings: Settings, cases_path: Path = CASES) -> Report:
    report = Report()
    raw = await asyncio.to_thread(cases_path.read_text, encoding="utf-8")
    cases = [json.loads(line) for line in raw.splitlines() if line.strip()]
    async with db.sessionmaker() as session:
        for case in cases:
            result = await retrieve(
                session,
                embedder,
                case["question"],
                case["role"],
                top_k=settings.retrieval_top_k,
                candidates=settings.retrieval_candidates,
                min_similarity=settings.min_vector_similarity,
            )
            titles = [c.document_title for c in result.chunks]
            label = f"[{case['role']}] {case['question']}"
            if case.get("expect_nothing"):
                if result.chunks:
                    report.false_positives.append(label)
                continue
            if case.get("forbidden"):
                if set(titles) & set(case["forbidden"]):
                    report.leaks.append(label)
                continue
            report.cases += 1
            if case["expected"] in titles:
                report.hits += 1
                report.reciprocal_ranks += 1 / (titles.index(case["expected"]) + 1)
            else:
                report.misses.append(label)
            if any(c.document_title == case["expected"] and c.section_title == case["section"] for c in result.chunks):
                report.section_hits += 1
            await session.rollback()
    return report


async def _main() -> None:
    settings = Settings()
    embedder = build_embedder(settings.embedding_provider, settings.embedding_model_name, settings.embedding_cache_dir)
    db = Database(settings.database_url)
    try:
        report = await evaluate(db, embedder, settings)
    finally:
        await db.dispose()
    print(json.dumps({"embedding_model": embedder.name, **report.summary()}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(_main())
