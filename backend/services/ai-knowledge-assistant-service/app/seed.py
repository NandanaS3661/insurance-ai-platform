"""Idempotent synthetic seed: ingest the sample documents in knowledge_samples/ (DATA_MODE=SYNTHETIC only).

Usage: ``python -m app.seed`` (docker: ``docker compose exec ai-knowledge-assistant-service python -m app.seed``).
Documents are processed synchronously so the command finishes when they are searchable.
"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select

from app.config import Settings
from app.embeddings import Embedder, build_embedder
from app.ingestion.extract import detect_mime
from app.ingestion.pipeline import FileStore, IngestionRunner
from app.models import KbDocument, KbDocumentVersion
from insurance_shared.common import Database

ADMIN_ID = UUID("0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d01")
DEMO_PRODUCT_ID = UUID("7a1d0c1e-0000-4000-8000-000000000001")
SAMPLES_DIR = Path(__file__).resolve().parents[1] / "knowledge_samples"

# file → (title, doc_type, audience, product_id)
SAMPLES: dict[str, tuple[str, str, str, UUID | None]] = {
    "demo-health-basic-policy-wording.md": (
        "Demo Health Basic — Policy Wording",
        "POLICY_WORDING",
        "PUBLIC",
        DEMO_PRODUCT_ID,
    ),
    "claims-procedure-guide.md": ("How to Make a Health Claim", "CLAIMS_GUIDE", "PUBLIC", None),
    "application-guide.md": ("Applying for a Policy", "APPLICATION_GUIDE", "PUBLIC", None),
    "customer-faq.md": ("Frequently Asked Questions", "FAQ", "PUBLIC", None),
    "underwriting-guidelines-internal.md": (
        "Underwriting Guidelines — Demo Health Basic",
        "UNDERWRITING_GUIDE",
        "STAFF",
        DEMO_PRODUCT_ID,
    ),
    "claims-review-sop-admin.md": ("Claims Review SOP", "SOP", "ADMIN", None),
}


async def seed(settings: Settings, embedder: Embedder | None = None) -> list[str]:
    if settings.data_mode != "SYNTHETIC":
        raise SystemExit("Refusing to seed demo knowledge: DATA_MODE is not SYNTHETIC")
    embedder = embedder or build_embedder(
        settings.embedding_provider, settings.embedding_model_name, settings.embedding_cache_dir
    )
    db = Database(settings.database_url)
    files = FileStore(settings.files_dir)
    runner = IngestionRunner(
        db, files, embedder, (settings.chunk_target_chars, settings.chunk_overlap_chars, settings.chunk_min_chars)
    )
    created: list[str] = []
    try:
        for file_name, (title, doc_type, audience, product_id) in SAMPLES.items():
            data = (SAMPLES_DIR / file_name).read_bytes()
            async with db.sessionmaker() as session:
                exists = await session.scalar(
                    select(KbDocument.id).where(KbDocument.title == title, KbDocument.status == "ACTIVE")
                )
                if exists:
                    continue
                document = KbDocument(
                    title=title, doc_type=doc_type, audience=audience, product_id=product_id, created_by=ADMIN_ID
                )
                session.add(document)
                await session.flush()
                version_id = uuid4()
                path = files.path_for(document.id, version_id, file_name)
                files.write(path, data)
                session.add(
                    KbDocumentVersion(
                        id=version_id,
                        document_id=document.id,
                        version_no=1,
                        file_name=file_name,
                        mime_type=detect_mime(file_name, data, 10 * 1024 * 1024),
                        size_bytes=len(data),
                        sha256=hashlib.sha256(data).hexdigest(),
                        storage_path=path,
                        uploaded_by=ADMIN_ID,
                    )
                )
                await session.commit()
            await runner.process(version_id)
            created.append(title)
    finally:
        await db.dispose()
    return created


def main() -> None:
    created = asyncio.run(seed(Settings()))
    print(f"Seeded {len(created)} knowledge document(s): {', '.join(created) if created else 'already present'}")


if __name__ == "__main__":
    main()
