# RAG add-on — AI Knowledge Assistant Service

This add-on gives the platform an assistant that answers questions **only from your own insurance documents**
(policy wordings, guides, FAQs, internal SOPs) and shows the passage behind every answer.

It is built as a **seventh service** (`ai-knowledge-assistant-service`) with **its own database**. None of the
existing services, databases, tables or tests are changed. All you do is:

1. copy in the new files (nothing is overwritten),
2. make 6 small additions to existing files (shown exactly below),
3. add 1–2 values to your `.env`,
4. build, start and seed.

---

## 1. What it does, in plain words

```
                 ┌──────────── ADMIN uploads PDF / DOCX / TXT / MD ────────────┐
                 ▼                                                             │
  extract text → clean → split into passages ("chunks") → turn each chunk      │
  into a vector (embedding) → store in knowledge-db (pgvector)                 │
                                                                               │
  CLIENT asks a question in the chat panel                                     │
     │                                                                         │
     ├─ 1. guard: trim, length limit, daily limit, flag prompt-injection text  │
     ├─ 2. retrieve: vector search + keyword search, fused (hybrid), ONLY over │
     │     documents this role may see (CLIENT → Public)                       │
     ├─ 3. nothing relevant?  → "I couldn't find that in our documents"        │
     │     (Claude is NOT called — no made-up answers)                         │
     ├─ 4. Claude gets the question + numbered passages [S1]..[Sn] and must    │
     │     reply as strict JSON: answer, which sources it used, needs_human    │
     ├─ 5. output guards check the answer: cites only real sources, every      │
     │     number appears in a source, no "your claim is approved"-style       │
     │     decisions → otherwise falls back to showing the passages            │
     └─ 6. answer + clickable citations shown; question logged (redacted)     │
           for 90 days with feedback 👍/👎 for admins to review ─────────────────┘
```

### Who can see what

| Role   | Documents searched                    | Can do                                           |
|--------|---------------------------------------|--------------------------------------------------|
| CLIENT | Public                                | Ask in the chat panel, give feedback             |
| AGENT  | Public + Staff                        | Ask (API), test retrieval (`/search`)            |
| ADMIN  | Public + Staff + Admin                | Upload, version, archive, re-index, review logs  |

The audience filter is applied **inside the SQL query**, so a client can never receive a staff passage, even
by asking cleverly. The tests check this (`test_client_answer_never_contains_staff_documents`, leakage cases in
`evals/`). The knowledge base holds **product/process documents only — no customer records**, so there is no
cross-customer data to leak; each user can only see their own question history.

### What the AI is NOT allowed to do

The prompt and the output guards both enforce: no approving/rejecting claims, no final premiums, no
eligibility decisions, no issuing policies, no payments, no changing records. If the model writes decision
language anyway, it is replaced by a safe "an agent must confirm this" sentence. The assistant never calls
other services — it only reads its own knowledge database.

### Answer modes (shown in the UI)

| Outcome                | When                                                  | Claude called? |
|------------------------|-------------------------------------------------------|----------------|
| `ANSWERED`             | Relevant passages found, model answer passed guards    | yes            |
| `INSUFFICIENT_CONTEXT` | Nothing relevant for this role                         | no             |
| `EXTRACTIVE`           | No `ANTHROPIC_API_KEY` set → shows best passages       | no             |
| `FALLBACK`             | Claude error/timeout or answer rejected by a guard     | tried          |

So the feature **works without an API key** (passages only), and gets full answers when you add one.

---

## 2. Files — what each one is

### New backend service — `backend/services/ai-knowledge-assistant-service/`

| File | What it does |
|---|---|
| `Dockerfile`, `requirements.txt`, `pyproject.toml`, `alembic.ini` | Same pattern as the other services. Adds `pgvector`, `pypdf`, `python-docx`, `fastembed`, `anthropic`, `python-multipart`. On start it runs migrations, then uvicorn. |
| `migrations/versions/0001_base_technical_tables.py` | The standard audit/idempotency tables every service has. |
| `migrations/versions/0002_knowledge_tables.py` | Enables `vector`; creates `kb_documents`, `kb_document_versions`, `kb_chunks` (text + 384-dim vector + full-text column, HNSW and GIN indexes) and `kb_queries` (question log). |
| `app/config.py` | All settings from environment variables (chunk size, top-k, model names, limits). The API key is a `SecretStr` — never logged, never sent to the browser. |
| `app/models.py` | SQLAlchemy models for the 4 tables. |
| `app/ingestion/extract.py` | Checks the file really is PDF/DOCX/TXT/MD (extension + content), max 10 MB; extracts text page by page; DOCX headings become section titles; removes page numbers, repeated headers and hyphenation. A scanned PDF with no text layer fails with a clear `NO_TEXT_LAYER` error (no OCR). |
| `app/ingestion/chunking.py` | Splits text into ~1800-character passages with 250 overlap, **never across section headings**, so each citation points to one section. |
| `app/ingestion/pipeline.py` | Background job: extract → chunk → embed → store, with status `PENDING → PROCESSING → READY/FAILED`. A new version replaces the old one's passages only once it is READY. Jobs interrupted by a restart resume automatically. |
| `app/embeddings.py` | Turns text into vectors. Default: `BAAI/bge-small-en-v1.5` running locally on CPU (no data leaves the server). If it can't be downloaded, it falls back to a simple offline "hashing" embedder and the admin page shows a **Basic search mode** warning. |
| `app/retrieval.py` | Hybrid search: vector similarity + PostgreSQL full-text, merged with Reciprocal Rank Fusion; role audience filter; only current, active versions. Weak matches are dropped, so off-topic questions return "not found". |
| `app/harness/prompts/answer.v1.md` | The system prompt (versioned file). |
| `app/harness/prompts.py` | JSON schema Claude must answer in; wraps passages as untrusted `<source>` blocks so text inside documents can't act as instructions. |
| `app/harness/llm.py` | Claude client: structured JSON output, timeout, retries, automatic fallback to the smaller model on overload/timeouts. |
| `app/harness/guards.py` | Input cleanup, injection detection, PII redaction before logging, and the output checks (citations, numbers, decision language). |
| `app/harness/answer.py` | The orchestrator for steps 1–6 above; daily per-user limit; writes the query log. |
| `app/api/ask.py` | `POST /api/v1/knowledge/ask`, `GET /suggestions`, `GET /chunks/{id}`, `POST /queries/{id}/feedback`, `POST /search` (agent/admin). |
| `app/api/documents.py` | Admin only: upload, list, edit, new version, reprocess, archive, stats, query log, re-index. Every change is written to the audit log (`KB_*` actions). |
| `app/main.py` | Wires it together with the shared `create_service_app` (JWT, errors, health/readiness, audit). Purges question logs older than 90 days. |
| `app/seed.py` + `knowledge_samples/*.md` | 6 **synthetic** demo documents (public policy wording, claims guide, application guide, FAQ; staff underwriting guide; admin claims SOP). |
| `app/evaluate.py` + `evals/retrieval_cases.jsonl` | Retrieval quality check: 16 relevance cases, 2 leakage cases, 1 "should find nothing" case. |
| `tests/` | 60 pytest tests (ingestion, chunking, guards, API, RBAC/leakage, Claude client with a mocked HTTP transport, evaluation). |

### Other new files

| File | What it does |
|---|---|
| `docker-compose.override.yml` (repo root) | Adds `knowledge-db` (pgvector image) and the new service. Docker Compose reads this file **automatically** next to `docker-compose.yml`, so `docker-compose.yml` is not edited. |
| `backend/gateway/tests/test_knowledge_routes.py` | Checks the new gateway routes. |
| `frontend/src/types/knowledge.ts`, `frontend/src/services/knowledge.ts` | Types and API calls. |
| `frontend/src/features/knowledge-assistant/*` | The client chat: floating button → side panel, product-aware ("Asking about Demo Health Basic" on a product page), suggestions, citations you can open, 👍/👎. |
| `frontend/src/features/knowledge-admin/KnowledgeBasePage.tsx` | Admin page: Documents (upload/versions/archive/re-index), Test retrieval (see exactly which passages a role would get — no AI call), Questions and feedback. |
| `frontend/tests/knowledgeAssistant.test.tsx` | 4 UI tests. |
| `docs/rag/RAG_SETUP.md` | This file. |

---

## 3. Step by step — where to add it

> Work in your project folder, e.g. `C:\Users\Administrator\Downloads\insurance-platform (1)\...\insurance-platform`
> (the folder that contains `docker-compose.yml`, `backend` and `frontend`).

### Step 1 — Copy the new files

Unzip `rag-addon.zip` **into the project folder** (the one with `docker-compose.yml`). The folders in the zip
match your project, so files land in the right places. If Windows asks to replace a file, answer **No** — the
zip contains no existing files.

```powershell
cd "C:\path\to\insurance-platform"
Expand-Archive -Path "$HOME\Downloads\rag-addon.zip" -DestinationPath . -Force
```

(`-Force` is safe here: every file in the zip is new. The `_edits/` folder it creates is only reference
material; you can delete it when you are done.)

### Step 2 — Six small edits to existing files

Only **add** the lines marked `+`. Nothing is removed. (The zip also contains `_edits/rag-edits.patch`; if you
use Git you can instead run `git apply _edits/rag-edits.patch`.)

**2a. `frontend/src/components/layout/RoleLayouts.tsx`** — show the chat on client pages

```tsx
 import { Outlet } from 'react-router-dom';
+import { AssistantLauncher } from '../../features/knowledge-assistant/AssistantLauncher';
 import { AppShell } from './AppShell';
```
and inside `ClientLayout`, right after `<Outlet />`:
```tsx
       <Outlet />
+      <AssistantLauncher />
     </AppShell>
```

**2b. `frontend/src/routes/router.tsx`** — admin page route. In the admin `children` list, directly
**above** the `path: 'audit'` entry:
```tsx
+              {
+                path: 'knowledge',
+                lazy: () =>
+                  import('../features/knowledge-admin/KnowledgeBasePage').then((m) => ({
+                    Component: m.KnowledgeBasePage,
+                  })),
+              },
               {
                 path: 'audit',
```

**2c. `frontend/src/components/layout/navigation.tsx`** — admin menu item
```tsx
 import AssessmentIcon from '@mui/icons-material/Assessment';
+import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome';
```
and in `ADMIN_NAV`, after the Products line:
```tsx
   { label: 'Products', to: '/admin/products', icon: <Inventory2Icon /> },
+  { label: 'AI knowledge', to: '/admin/knowledge', icon: <AutoAwesomeIcon /> },
```

**2d. `backend/gateway/conf.d/gateway.conf`** — route `/api/v1/knowledge` to the new service. Paste this block
directly **above** the line `# Any other /api path is unknown.`:
```nginx
  # ---- AI Knowledge Assistant Service (RAG add-on) ----
  location = /api/v1/knowledge/ask {
    limit_req zone=ai burst=5 nodelay;
    set $knowledge http://ai-knowledge-assistant-service:8000;
    proxy_pass $knowledge;
  }
  location ~ ^/api/v1/knowledge/documents(/[^/]+/versions)?$ {
    client_max_body_size 12m;
    limit_req zone=upload burst=10 nodelay;
    set $knowledge http://ai-knowledge-assistant-service:8000;
    proxy_pass $knowledge;
  }
  location /api/v1/knowledge {
    limit_req zone=api burst=50 nodelay;
    set $knowledge http://ai-knowledge-assistant-service:8000;
    proxy_pass $knowledge;
  }
```
(Questions use the stricter `ai` rate limit; uploads may be up to 12 MB at the gateway, 10 MB in the service.)

**2e. `.env.example`** (optional, documentation only) — append the block from §4 below without real values.

**2f. `Makefile`** — not required. If you want `make test-services` to include the new service, add
`ai-knowledge-assistant-service` to the end of the `SERVICES :=` line. (Left out of the patch on purpose so
your Makefile stays unchanged.)

### Step 3 — Add to your real `.env` (never commit it)

Generate a random database password in PowerShell:
```powershell
-join ((48..57)+(65..90)+(97..122) | Get-Random -Count 32 | % {[char]$_})
```
Then add to the bottom of `.env`:
```
KNOWLEDGE_DB_PASSWORD=<paste the random value>
RAG_LLM_MODEL=claude-sonnet-5-5
RAG_LLM_FALLBACK_MODEL=claude-haiku-5-5
EMBEDDING_PROVIDER=local
```
`ANTHROPIC_API_KEY` is the same key your `.env` already has. If it is empty, the assistant still works in
passages-only mode. The key is read only by the backend container — it never reaches the browser.

### Step 4 — Build, start, seed

```powershell
docker compose up -d --build ai-knowledge-assistant-service gateway frontend
docker compose ps
docker compose exec ai-knowledge-assistant-service python -m app.seed
```
- First start downloads the embedding model (~130 MB) into a volume — give it a minute; check with
  `docker compose logs -f ai-knowledge-assistant-service`.
- `docker compose ps` should show `knowledge-db` and `ai-knowledge-assistant-service` as **healthy**.
- Open http://localhost:8080 and press **Ctrl+F5**.

### Step 5 — Try it

- **Client** (`client.arjun@example.test`): open a product → click the ✦ button bottom-right → pick a suggestion, e.g.
  "Which documents do I need to apply?". Click a citation chip to see the passage. Ask "What is the capital of
  France?" → it says it couldn't find that.
- **Admin**: menu **AI knowledge** → upload a PDF/DOCX/TXT (status goes Pending → Ready) → **Test retrieval**,
  search "tobacco loading" as Client (public wording only) vs Agent (also the staff underwriting guide).
- If the admin page shows **Basic search mode**, the model download failed: make sure the container has
  internet, then `docker compose restart ai-knowledge-assistant-service` and click **Re-index**.

### Optional — run its tests and evaluation

```powershell
docker compose exec ai-knowledge-assistant-service python -m app.evaluate
```
(pytest for this service needs a local PostgreSQL with pgvector, like the other service suites.)

---

## 4. Configuration reference

| Variable | Default | Meaning |
|---|---|---|
| `KNOWLEDGE_DB_PASSWORD` | — (required) | Password of the separate knowledge database |
| `ANTHROPIC_API_KEY` | empty | Enables generated answers; empty = passages only |
| `RAG_LLM_MODEL` / `RAG_LLM_FALLBACK_MODEL` | `claude-sonnet-5-5` / `claude-haiku-5-5` | Main and fallback model |
| `EMBEDDING_PROVIDER` | `local` | `local` (bge-small) or `hashing` (offline, lower quality) |
| `RETRIEVAL_TOP_K` | 6 | Passages given to the model |
| `DAILY_QUESTION_LIMIT` | 100 | Questions per user per day |
| `QUERY_RETENTION_DAYS` | 90 | How long the redacted question log is kept |
| `MAX_UPLOAD_MB` | 10 | Upload size limit |

---

## 5. Honest status — what was and wasn't verified

Verified in the build sandbox:
- 60 service tests; 4 new UI tests; all 43 frontend tests; 3 new gateway tests (all 25 gateway tests);
  the existing shared/identity/product/other service suites all still pass; ruff, mypy, tsc, eslint, prettier
  clean; `nginx -t` OK; `docker compose config` OK.
- A full browser walkthrough (client chat, citations, feedback, "not found", admin upload → Ready, test
  retrieval as client vs agent) against the real service and a real PostgreSQL + pgvector.

**Not** verified there (sandbox network limits) — please check on your machine:
- The real `bge-small` embedding model download: Hugging Face was blocked, so the walkthrough ran in the
  hashing fallback ("Basic search mode"). Retrieval quality will be better with the real model.
- A real Claude API call: the request format was checked against a mocked HTTP transport and a simulated
  API server, not Anthropic's live API.
- Pulling the `pgvector/pgvector:pg16` Docker image (the same extension was tested installed natively).

Known limits: no OCR for scanned PDFs; the current SDK has no `temperature` setting, so answers rely on the
strict prompt + JSON schema + guards for consistency; the chat UI is enabled for clients only (the API already
supports agent/admin, so adding it to those layouts later is one line each).

---

## 6. Using gpt-oss-20b instead of Claude

The service can call any **OpenAI-compatible** chat API (`app/harness/openai_compat.py`). The prompt, guards,
citations and fallbacks are the same as with Claude. Set these in `.env` (pick the block for where your key is from):

| Provider | `LLM_BASE_URL` | `RAG_LLM_MODEL` | `LLM_API_KEY` |
|---|---|---|---|
| OpenRouter | `https://openrouter.ai/api/v1` | `openai/gpt-oss-20b` | your OpenRouter key (`sk-or-…`) |
| Groq | `https://api.groq.com/openai/v1` | `openai/gpt-oss-20b` | your Groq key (`gsk_…`) |
| Ollama on your PC | `http://host.docker.internal:11434/v1` | `gpt-oss:20b` | leave empty |

plus, for all of them:
```
RAG_LLM_PROVIDER=openai_compatible
RAG_LLM_FALLBACK_MODEL=
RAG_LLM_REASONING_EFFORT=low
RAG_LLM_MAX_TOKENS=4000
```
Then `docker compose up -d --force-recreate ai-knowledge-assistant-service` (a plain restart does not reload `.env`).

- `RAG_LLM_MAX_TOKENS=4000`: gpt-oss "thinks" before answering and that counts against the limit; 1200 is too low.
- `RAG_LLM_REASONING_EFFORT=low`: faster, cheaper, enough for answering from given passages. Remove the line if
  your provider rejects it (the client then retries without it automatically).
- `RAG_LLM_FALLBACK_MODEL` empty = no second model; or set e.g. `openai/gpt-oss-120b`.
- The key is read only by the backend container; it never reaches the browser. Never commit `.env`.
- To switch back to Claude: `RAG_LLM_PROVIDER=anthropic` and the Claude model names.
