"""Retrieval quality gate on the seeded sample documents (with the offline hashing embedder).

The thresholds are deliberately modest for the lexical fallback embedder; with the local bge model, run
``python -m app.evaluate`` and expect higher scores. Leakage and false positives must always be zero.
"""

from app.config import Settings
from app.embeddings import HashingEmbedder
from app.evaluate import evaluate
from insurance_shared.common import Database


async def test_retrieval_quality_and_no_leakage(settings: Settings) -> None:
    db = Database(settings.database_url)
    try:
        report = await evaluate(db, HashingEmbedder(), settings)
    finally:
        await db.dispose()
    summary = report.summary()
    print(summary)
    assert summary["leaks"] == [] and summary["false_positives"] == []
    assert summary["hit_rate_at_k"] >= 0.9, summary
    assert summary["section_hit_rate_at_k"] >= 0.75, summary
