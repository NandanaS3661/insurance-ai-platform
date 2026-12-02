"""Knowledge base: documents, versions (= ingestion jobs), chunks with pgvector embeddings, query log.

Revision ID: 0002
Revises: 0001

Data ownership: this service stores only knowledge documents and its own Q&A telemetry. Customer, policy, claim,
application and payment records stay in their own services and are never copied here.
"""

from alembic import op

from insurance_shared.common.technical_tables import run_sql_script

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UPGRADE_SQL = r"""
CREATE EXTENSION IF NOT EXISTS vector;

-- One logical document (e.g. "Demo Health Basic — policy wording"). Its content lives in versions.
CREATE TABLE kb_documents (
  id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  title              TEXT NOT NULL CHECK (char_length(title) BETWEEN 3 AND 200),
  doc_type           TEXT NOT NULL CHECK (doc_type IN ('PRODUCT_BROCHURE','POLICY_WORDING','CLAIMS_GUIDE',
                                                      'UNDERWRITING_GUIDE','APPLICATION_GUIDE','FAQ','SOP','OTHER')),
  -- Who may retrieve it: PUBLIC = clients, agents, admins; STAFF = agents, admins; ADMIN = admins only.
  audience           TEXT NOT NULL CHECK (audience IN ('PUBLIC','STAFF','ADMIN')),
  product_id         UUID,               -- id in the Product Service (no cross-database FK by design)
  status             TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','ARCHIVED')),
  current_version_id UUID,               -- the READY version that retrieval uses; NULL until the first is ready
  created_by         UUID NOT NULL,
  version            INTEGER NOT NULL DEFAULT 1,   -- optimistic lock
  created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
  archived_at        TIMESTAMPTZ
);
CREATE INDEX ix_kb_documents_status ON kb_documents (status, audience);
CREATE INDEX ix_kb_documents_product ON kb_documents (product_id) WHERE product_id IS NOT NULL;
CREATE TRIGGER trg_kb_documents_updated BEFORE UPDATE ON kb_documents FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Each uploaded file is a version; the row doubles as the ingestion job (status, attempts, error).
CREATE TABLE kb_document_versions (
  id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id      UUID NOT NULL REFERENCES kb_documents(id),
  version_no       INTEGER NOT NULL CHECK (version_no >= 1),
  file_name        TEXT NOT NULL,
  mime_type        TEXT NOT NULL,
  size_bytes       INTEGER NOT NULL CHECK (size_bytes > 0),
  sha256           CHAR(64) NOT NULL,
  storage_path     TEXT NOT NULL,
  status           TEXT NOT NULL DEFAULT 'PENDING'
                   CHECK (status IN ('PENDING','PROCESSING','READY','FAILED','SUPERSEDED')),
  attempts         INTEGER NOT NULL DEFAULT 0,
  error_code       TEXT,
  error_message    TEXT,
  page_count       INTEGER,
  chunk_count      INTEGER,
  embedding_model  TEXT,
  uploaded_by      UUID NOT NULL,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at       TIMESTAMPTZ,
  processed_at     TIMESTAMPTZ,
  CONSTRAINT uq_kb_version_no UNIQUE (document_id, version_no),
  CONSTRAINT ck_kb_failed_has_error CHECK (status <> 'FAILED' OR error_code IS NOT NULL)
);
CREATE INDEX ix_kb_versions_status ON kb_document_versions (status, created_at);
CREATE INDEX ix_kb_versions_sha ON kb_document_versions (sha256);

ALTER TABLE kb_documents
  ADD CONSTRAINT fk_kb_documents_current_version FOREIGN KEY (current_version_id) REFERENCES kb_document_versions(id);

-- Retrieval units. Only chunks of a document's current version (and active document) are ever searched.
CREATE TABLE kb_chunks (
  id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id      UUID NOT NULL REFERENCES kb_documents(id),
  version_id       UUID NOT NULL REFERENCES kb_document_versions(id) ON DELETE CASCADE,
  chunk_index      INTEGER NOT NULL CHECK (chunk_index >= 0),
  section_title    TEXT,
  page_from        INTEGER,
  page_to          INTEGER,
  content          TEXT NOT NULL CHECK (char_length(content) > 0),
  char_count       INTEGER NOT NULL,
  content_tsv      TSVECTOR GENERATED ALWAYS AS
                   (setweight(to_tsvector('english', coalesce(section_title, '')), 'A')
                    || setweight(to_tsvector('english', content), 'D')) STORED,
  embedding        VECTOR(384),
  embedding_model  TEXT,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_kb_chunk UNIQUE (version_id, chunk_index)
);
CREATE INDEX ix_kb_chunks_embedding ON kb_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ix_kb_chunks_tsv ON kb_chunks USING gin (content_tsv);
CREATE INDEX ix_kb_chunks_document ON kb_chunks (document_id);

-- Q&A telemetry. Questions are stored redacted; expires_at drives the retention purge.
CREATE TABLE kb_queries (
  id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id            UUID NOT NULL,
  user_role          TEXT NOT NULL CHECK (user_role IN ('CLIENT','AGENT','ADMIN')),
  question_redacted  TEXT NOT NULL,
  product_id         UUID,
  outcome            TEXT NOT NULL CHECK (outcome IN ('ANSWERED','INSUFFICIENT_CONTEXT','EXTRACTIVE','FALLBACK')),
  answer             TEXT NOT NULL,
  citations          JSONB NOT NULL DEFAULT '[]',
  retrieved_chunk_ids UUID[] NOT NULL DEFAULT '{}',
  top_score          DOUBLE PRECISION,
  model              TEXT,
  prompt_version     TEXT,
  embedding_model    TEXT,
  retrieval_ms       INTEGER,
  llm_ms             INTEGER,
  total_ms           INTEGER NOT NULL,
  input_tokens       INTEGER,
  output_tokens      INTEGER,
  safety_flags       TEXT[] NOT NULL DEFAULT '{}',
  feedback           TEXT CHECK (feedback IN ('UP','DOWN')),
  feedback_comment   TEXT CHECK (char_length(feedback_comment) <= 500),
  created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at         TIMESTAMPTZ NOT NULL
);
CREATE INDEX ix_kb_queries_user_day ON kb_queries (user_id, created_at);
CREATE INDEX ix_kb_queries_expires ON kb_queries (expires_at);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS kb_queries;
DROP TABLE IF EXISTS kb_chunks;
ALTER TABLE IF EXISTS kb_documents DROP CONSTRAINT IF EXISTS fk_kb_documents_current_version;
DROP TABLE IF EXISTS kb_document_versions;
DROP TABLE IF EXISTS kb_documents;
"""


def upgrade() -> None:
    run_sql_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    run_sql_script(op.get_bind(), DOWNGRADE_SQL)
