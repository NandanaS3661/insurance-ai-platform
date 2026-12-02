// AI Knowledge Assistant Service types (RAG add-on).
import type { Role } from './api';

export type AskOutcome = 'ANSWERED' | 'INSUFFICIENT_CONTEXT' | 'EXTRACTIVE' | 'FALLBACK';

export interface Citation {
  number: number;
  chunk_id: string;
  document_id: string;
  document_title: string;
  doc_type: string;
  section: string | null;
  page: number | null;
  excerpt: string;
}

export interface AskResponse {
  query_id: string;
  outcome: AskOutcome;
  answer_markdown: string;
  citations: Citation[];
  needs_human: boolean;
  disclaimer: string;
}

export interface SourcePassage {
  chunk_id: string;
  document_id: string;
  document_title: string;
  doc_type: string;
  section: string | null;
  page_from: number | null;
  page_to: number | null;
  content: string;
}

export type DocType =
  | 'PRODUCT_BROCHURE'
  | 'POLICY_WORDING'
  | 'CLAIMS_GUIDE'
  | 'UNDERWRITING_GUIDE'
  | 'APPLICATION_GUIDE'
  | 'FAQ'
  | 'SOP'
  | 'OTHER';
export type Audience = 'PUBLIC' | 'STAFF' | 'ADMIN';
export type IngestionStatus = 'PENDING' | 'PROCESSING' | 'READY' | 'FAILED' | 'SUPERSEDED';

export interface KbVersion {
  id: string;
  version_no: number;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  status: IngestionStatus;
  attempts: number;
  error_code: string | null;
  error_message: string | null;
  page_count: number | null;
  chunk_count: number | null;
  embedding_model: string | null;
  created_at: string;
  processed_at: string | null;
}

export interface KbDocument {
  id: string;
  title: string;
  doc_type: DocType;
  audience: Audience;
  product_id: string | null;
  status: 'ACTIVE' | 'ARCHIVED';
  current_version_id: string | null;
  latest_version: KbVersion | null;
  versions?: KbVersion[];
  version: number;
  created_at: string;
  updated_at: string;
}

export interface KbStats {
  documents_active: number;
  chunks: number;
  versions_by_status: Record<'PENDING' | 'PROCESSING' | 'READY' | 'FAILED', number>;
  failed_versions: (KbVersion & { document_id: string })[];
  embedding: { model: string; degraded: boolean; chunks_needing_reindex: number };
  llm: { configured: boolean; model: string | null };
  queries_last_30_days: {
    by_outcome: Partial<Record<AskOutcome, number>>;
    feedback: { UP: number; DOWN: number };
    avg_total_ms: number | null;
    avg_retrieval_ms: number | null;
    avg_llm_ms: number | null;
  };
}

export interface SearchHit {
  chunk_id: string;
  document_id: string;
  document_title: string;
  audience: Audience;
  section: string | null;
  page: number | null;
  vector_score: number | null;
  keyword_score: number | null;
  excerpt: string;
}

export interface KbQueryLog {
  id: string;
  created_at: string;
  user_role: Role;
  question: string;
  outcome: AskOutcome;
  citations: number;
  top_score: number | null;
  model: string | null;
  total_ms: number;
  retrieval_ms: number | null;
  llm_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  safety_flags: string[];
  feedback: 'UP' | 'DOWN' | null;
}
