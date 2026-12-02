// AI Knowledge Assistant Service endpoints (RAG add-on). Calls go through the gateway like every other service.
import type { Page, Role } from '../types/api';
import type {
  AskResponse,
  Audience,
  DocType,
  KbDocument,
  KbQueryLog,
  KbStats,
  KbVersion,
  SearchHit,
  SourcePassage,
} from '../types/knowledge';
import { http } from './http';

const KB = '/knowledge';

export interface ChatTurn {
  question: string;
  answer: string;
}

export async function askQuestion(question: string, history: ChatTurn[], productId?: string | null) {
  const body = { question, history: history.slice(-3), ...(productId ? { product_id: productId } : {}) };
  return (await http.post<AskResponse>(`${KB}/ask`, body)).data;
}

export async function sendFeedback(queryId: string, rating: 'UP' | 'DOWN', comment?: string): Promise<void> {
  await http.post(`${KB}/queries/${queryId}/feedback`, { rating, ...(comment ? { comment } : {}) });
}

export async function getSuggestions(): Promise<string[]> {
  return (await http.get<{ items: string[] }>(`${KB}/suggestions`)).data.items;
}

export async function getSource(chunkId: string): Promise<SourcePassage> {
  return (await http.get<SourcePassage>(`${KB}/chunks/${chunkId}`)).data;
}

// ---- admin ----------------------------------------------------------------------------------
export async function listKbDocuments(params: { status?: string; audience?: string; q?: string; page?: number } = {}) {
  const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== '' && v !== undefined));
  return (await http.get<Page<KbDocument>>(`${KB}/documents`, { params: { page_size: 50, ...clean } })).data;
}

export async function getKbDocument(id: string): Promise<KbDocument> {
  return (await http.get<KbDocument>(`${KB}/documents/${id}`)).data;
}

export interface UploadInput {
  file: File;
  title: string;
  doc_type: DocType;
  audience: Audience;
  product_id?: string | null;
}

const multipart = { headers: { 'Content-Type': 'multipart/form-data' } };

export async function uploadKbDocument(input: UploadInput): Promise<KbDocument> {
  const form = new FormData();
  form.append('file', input.file);
  form.append('title', input.title);
  form.append('doc_type', input.doc_type);
  form.append('audience', input.audience);
  if (input.product_id) form.append('product_id', input.product_id);
  return (await http.post<KbDocument>(`${KB}/documents`, form, multipart)).data;
}

export async function uploadKbVersion(documentId: string, file: File): Promise<KbVersion> {
  const form = new FormData();
  form.append('file', file);
  return (await http.post<KbVersion>(`${KB}/documents/${documentId}/versions`, form, multipart)).data;
}

export async function updateKbDocument(
  id: string,
  body: { version: number; title?: string; doc_type?: DocType; audience?: Audience; product_id?: string | null },
): Promise<KbDocument> {
  return (await http.patch<KbDocument>(`${KB}/documents/${id}`, body)).data;
}

export async function reprocessKbVersion(documentId: string, versionId: string): Promise<KbVersion> {
  return (await http.post<KbVersion>(`${KB}/documents/${documentId}/versions/${versionId}/reprocess`)).data;
}

export async function archiveKbDocument(id: string, version: number): Promise<void> {
  await http.delete(`${KB}/documents/${id}`, { params: { version } });
}

export async function kbStats(): Promise<KbStats> {
  return (await http.get<KbStats>(`${KB}/stats`)).data;
}

export async function kbQueries(params: { outcome?: string; feedback?: string; page?: number } = {}) {
  const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== '' && v !== undefined));
  return (await http.get<Page<KbQueryLog>>(`${KB}/queries`, { params: { page_size: 25, ...clean } })).data;
}

export async function searchKnowledge(query: string, asRole?: Role) {
  const body = { query, ...(asRole ? { as_role: asRole } : {}) };
  return (
    await http.post<{ as_role: Role; embedding_model: string; elapsed_ms: number; items: SearchHit[] }>(
      `${KB}/search`,
      body,
    )
  ).data;
}

export async function reindexKnowledge(): Promise<void> {
  await http.post(`${KB}/reindex`);
}
