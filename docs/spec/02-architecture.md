# 02 — Architecture

## Component map

```
┌────────────────────────────── Browser ──────────────────────────────┐
│  Next.js + Tailwind                                                 │
│  ├─ Document Library (upload, status, retry, warnings, tables)      │
│  └─ Q&A Workspace (streaming answer | PDF.js viewer + highlights)   │
└───────────────┬─────────────────────────────────────────────────────┘
                │ REST (JSON) + SSE (answer stream)
┌───────────────▼─────────────────────────────────────────────────────┐
│  FastAPI app                                                        │
│  ├─ /documents   upload, list, detail, retry                        │
│  ├─ /queries     ask question (SSE stream), history                 │
│  ├─ /stats       usage, tokens, failures                            │
│  └─ /eval        run evaluation suite                               │
└───────┬───────────────────────────────┬─────────────────────────────┘
        │ writes                        │ enqueues page jobs
┌───────▼───────────────┐      ┌────────▼────────────┐
│  Postgres             │      │  Redis (broker)     │
│  ├─ documents, pages  │      └────────┬────────────┘
│  ├─ chunks + pgvector │               │
│  ├─ tables, cells     │      ┌────────▼────────────────────────────┐
│  ├─ figures, warnings │      │  Celery worker(s) — INGESTION       │
│  ├─ ingestion_units   │◄─────┤  per page:                          │
│  ├─ query_logs        │      │   1. Docling extract (text/tables/  │
│  └─ citations         │      │      figures + bbox + provenance)   │
└───────▲───────────────┘      │   2. OCR fallback if scanned        │
        │ results              │   3. Store chunk/tables/cells       │
        │                      │   4. Embed chunks (OpenRouter, batched) │
        │                      │   5. Mark unit done/failed          │
        │                      └────────┬────────────────────────────┘
        │                               │ paced requests (RPM limit)
        │                      ┌────────▼────────────┐
        └──────────────────────┤  OpenRouter (free)  │
   chat draft + verification   │  chat + vision      │
                               │  embed + rerank     │
                               └─────────────────────┘
```

## Two storage views, one provenance layer

- **Structured view:** `tables` + `table_cells` — grids with labeled columns and numeric values. Serves exact numeric questions.
- **Semantic view:** `chunks` with embedding + full-text index. Serves narrative questions.
- **Provenance:** both views store `document_id`, `page_number`, and (where meaningful) a bbox rectangle. This is what makes citations and highlights uniform.

## Query flow (question → answer)

1. **Router** (rule-based, no LLM): numeric/comparison/aggregation pattern → table path; narrative → text path; low confidence → both.
2. **Table path:** LLM (OpenRouter) translates the question into a read-only SQL query over a restricted view of `table_cells`; validated (SELECT only, LIMIT enforced) and executed; results carry cell → table → page provenance.
3. **Text path:** vector top-20 (pgvector) + keyword top-20 (tsvector) → Reciprocal Rank Fusion → **reranker model (`nemotron-3.5-rerank-8b:free`)** → keep top 8 chunks.
4. **Context assembly:** evidence items are labeled with their provenance ids.
5. **Draft:** OpenRouter chat model streams an answer that must cite `[doc, page, table/region]` per claim, strictly from evidence.
6. **Verification:** each citation is checked against stored evidence (numbers must match cited cells/tables; claims must be supported by the cited chunk). Unverifiable claims are removed.
7. **Refusal:** if no evidence, or verification empties the answer → explicit refusal message (streamed like any answer).
8. **Log:** tokens, route, latency, citations → `query_logs` + `citations`.

## Authentication (added by decision)

- FastAPI middleware validates the JWT on every non-auth request; roles: `admin`, `member`.
- Ownership scoping: `documents` and `query_logs` carry `owner_id`; children inherit protection through their document. Active queries filter by owner unless the caller is admin.
- Refresh tokens: random opaque strings, hashed at rest, rotated on every use; presenting a revoked token revokes the user's entire token family (theft detection).
- Password reset: single-use hashed token, 30-minute life; dev mode surfaces it in the response (no email service locally).

## Repository layout (single monorepo)

```
papertrail-doc-qa/
├── backend/        # FastAPI app — routes (thin) → services (logic) → db gateway
├── worker/         # Celery + ingestion tasks (imports backend.app.db.gateway)
├── frontend/       # Next.js + Tailwind + PDF.js
├── db/             # Flyway: migrations/V__*.sql (schema) + R__*.sql (functions/procedures)
├── docs/spec/      # this blueprint
└── docker-compose.yml
```

One repo, one clone, one `docker compose up`. FE and BE share no code — the HTTP contract (04) is their only coupling, so splitting into separate repos later is a mechanical chore, not a redesign.

## Data access (no ORM — decided)

- Business code never hand-writes SQL. The single entry point is the gateway: `execute_query(kind, name, params)` (`backend/app/db/gateway.py`, psycopg connection pool in `pool.py`).
  - `kind="read"` → `SELECT * FROM fn_name(param…)`
  - `kind="write"` → `CALL sp_name(param…)`
- Reads are Postgres **functions** (`fn_<domain>_<action>`); writes are **procedures** (`sp_<domain>_<action>`, transaction control inside the procedure).
- **Only services call the gateway** — routes stay thin (validate → call service → shape response); the worker uses the same gateway.
- Business *thinking* (question routing, OpenRouter calls, verification) stays in Python services; the DB owns its *data operations* — including `fn_chunks_search` (vector + keyword search) which lives next to the data it searches.
- Flyway runs as a one-shot container after Postgres is healthy, before backend/worker start: fresh clone → `docker compose up` → database fully built, zero manual steps.

## Function/SP return contract (JSON — decided)

- Every read function (`fn_*`) returns **exactly one jsonb value**: a JSON **object** for a single entity, a JSON **array** for lists. The gateway unwraps the single jsonb column and hands the caller the parsed dict/list.
- Every write procedure (`sp_*`) reports its result through a single `INOUT p_result jsonb` parameter (e.g. `{"document_id": 42}` on success, `{"duplicate": true, "existing_document_id": 7, "existing_filename": "a.pdf"}` on conflict) — no exception coupling across the boundary; the service maps the JSON to its typed errors.
- **Exception:** the `vw_qa_cells` view stays tabular — the text-to-SQL path (spec 06) generates queries against a relational view; that is its purpose. Views are not functions.

## Logging (decided)

- Python `logging` configured in `app/core/logging.py`: format `timestamp LEVEL [module] message`; console handler (visible in `docker compose logs`) + **RotatingFileHandler** writing to `storage/logs/backend.log` (backend) and `storage/logs/worker.log` (worker) — 10 MB per file, 5 backups (the `storage/` volume persists them).
- Request logging middleware: every API request logs method, path, status code, duration_ms.
- Worker: every task logs start/finish/duration and the unit it processed; failures log the full error.
- Level from env (`LOG_LEVEL`, default INFO). Logs are debug evidence — "no silent data loss" extends here: warnings and errors always carry context.

## Concurrency & scaling notes (feeds ARCHITECTURE.md)

- Ingestion units are per-page jobs on Redis; workers are stateless — run 1 or 8, no code change.
- Unit claiming is atomic via the queue; no double processing.
- Query latency is bounded: fixed top-k retrieval, indexed lookups; grows sub-linearly with corpus size (pgvector HNSW/IVFFlat + GIN index).
- OpenRouter pacing: token-bucket rate limiter in the worker; on HTTP 429 → exponential backoff, job stays alive.
- **TEMPORARY test chat provider (Z.ai GLM):** `CHAT_PROVIDER=zai` + `ZAI_*` env settings route CHAT calls (draft answers + SQL generation) to Z.ai — same OpenAI-compatible wire shape. Chat only; embeddings stay on OpenRouter/nemotron. Explicit config selection, no auto-detection. Remove when the OpenRouter budget resets; revert = delete the `ZAI_*` config.
- **Question-embed fallback (ask flow):** when the question-embedding call is rate-limited (429), the text path degrades to keyword-only retrieval (keyword top-8, no RRF) instead of failing the question — weaker but unblocks answering; full dual-path resumes when the budget resets. Other embedding failures still surface.

## Failure philosophy

- A page failing 3 attempts → `failed` unit; document becomes `partial` (with done pages intact), never reprocessed from page 1.
- Extraction problems → `warnings` rows + UI badges; content is flagged, never silently dropped.
