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
        │                      │   4. Embed chunk (local model)      │
        │                      │   5. Mark unit done/failed          │
        │                      └────────┬────────────────────────────┘
        │                               │ paced requests (RPM limit)
        │                      ┌────────▼────────────┐
        └──────────────────────┤  OpenRouter (free)  │
   chat draft + verification   │  chat model +       │
                               │  vision model       │
                               └─────────────────────┘
```

## Two storage views, one provenance layer

- **Structured view:** `tables` + `table_cells` — grids with labeled columns and numeric values. Serves exact numeric questions.
- **Semantic view:** `chunks` with embedding + full-text index. Serves narrative questions.
- **Provenance:** both views store `document_id`, `page_number`, and (where meaningful) a bbox rectangle. This is what makes citations and highlights uniform.

## Query flow (question → answer)

1. **Router** (rule-based, no LLM): numeric/comparison/aggregation pattern → table path; narrative → text path; low confidence → both.
2. **Table path:** LLM (OpenRouter) translates the question into a read-only SQL query over a restricted view of `table_cells`; validated (SELECT only, LIMIT enforced) and executed; results carry cell → table → page provenance.
3. **Text path:** top-k by vector similarity (pgvector) + top-k by keyword rank (tsvector), merged (Reciprocal Rank Fusion), k ≈ 8 chunks.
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

## Concurrency & scaling notes (feeds ARCHITECTURE.md)

- Ingestion units are per-page jobs on Redis; workers are stateless — run 1 or 8, no code change.
- Unit claiming is atomic via the queue; no double processing.
- Query latency is bounded: fixed top-k retrieval, indexed lookups; grows sub-linearly with corpus size (pgvector HNSW/IVFFlat + GIN index).
- OpenRouter pacing: token-bucket rate limiter in the worker; on HTTP 429 → exponential backoff, job stays alive.

## Failure philosophy

- A page failing 3 attempts → `failed` unit; document becomes `partial` (with done pages intact), never reprocessed from page 1.
- Extraction problems → `warnings` rows + UI badges; content is flagged, never silently dropped.
