# PaperTrail — Architecture

Multi-modal document ETL and citation-verified Q&A. Upload PDFs → per-page
extraction (text, tables, figures) → embeddings → ask questions → streamed
answers where **every claim carries a citation that opens the exact page** —
and unanswerable questions get an honest refusal instead of an invention.

> The full specification lives in `docs/spec/00–09`. This document is the
> map; the specs are the law.

---

## Stack

| Layer | Choice | Why |
|---|---|---|
| API | FastAPI (async) | Thin routes → services → a DB gateway; SSE streaming for answers |
| DB | Postgres 17 + pgvector | Relational + vectors in one store; `halfvec` HNSW index for 2048-dim embeddings |
| Queue | Celery + Redis | Durable per-page ingestion tickets with checkpointing |
| Extraction | Docling 2.158.0 | Per-page text/tables/figures with provenance (page + bbox) + OCR confidence |
| Frontend | Next.js 14 (App Router) | Library, Q&A workspace, Stats/Eval screens — v3 design language |
| Embeddings | OpenRouter `nemotron` (2048-dim) | One batched call per page |
| Chat | OpenAI-compatible provider (currently Z.ai GLM — a TEMPORARY test override) | Streaming drafts + text-to-SQL |

---

## Ingestion pipeline (spec 05)

```
POST /api/documents
  → validate (PDF magic bytes, size) → hash → duplicate check (409)
  → save storage/{hash16}/v1/original.pdf
  → documents row + version row + ONE ingestion_unit PER PAGE
  → dispatch process_page(document, version, page)
```

Each unit is an **idempotent checkpoint ticket**:

1. **claim** atomically (15-min lease; expired leases are re-claimable)
2. Docling `convert(page_range=(n,n))` → texts / tables / figures + provenance
3. **embed** the page's chunks — ALL chunks of a page in ONE request (spec 05
   batching; per-page batching never degrades quality — vectors are identical)
4. store chunks + tables (+ `table_cells` with `column_name` backfilled from
   the header row) + warnings + figure rows
5. **complete** the unit; when the last unit completes, **finalize** the
   document (`ready` / `partial` / `failed`)

### Rate-limit resilience

* client pacing: `RATE_LIMIT_RPM` (15/min → a 4s minimum gap)
* burst 429 → wait 5s/15s, 2 retries
* **daily-cap 429 → circuit breaker**: the document pauses
  `rate_limited` (a PAUSE, never an error), the 429 stays recorded on the
  unit, remaining units stay pending — **no auto-retry** (user decision):
  the manual Retry button is the only resume path
* every rejection is recorded per-unit — nothing is silently dropped (NFR2)

---

## Retrieval and answering (spec 06)

```
question
  → route: table words? → both | table | text
  → TABLE path: text-to-SQL over vw_qa_cells (read-only role, 5s timeout,
    1 repair, shape guard → text fallback on any deviation)
  → TEXT path: vector top-20 + keyword top-20 → RRF (k=60) → top-8 evidence
  → numbered evidence blocks → streamed draft
  → [n] citation markers → verify (numbers-in-chunk + keyword overlap)
  → citations persisted with verified flags → SSE stream to the UI
```

* **Refusal protocol**: insufficient evidence → the model emits
  `[[INSUFFICIENT_EVIDENCE]]` → the backend replaces it with the user-facing
  refusal. Prompt-injection guard: the marker is neutralized inside evidence
  content and user input.
* **Read-only enforcement**: generated SQL runs under `SET LOCAL ROLE
  qa_readonly` (a NOLOGIN role) with a 5s statement timeout — exfiltration,
  DML, and DoS are structurally closed.
* **Embed degradation**: a question-embed 429 degrades to keyword-only
  retrieval (`meta.degraded: true`) — never a silent crash; other embed
  failures surface.

---

## Data model highlights (spec 03)

* `documents` → `document_versions` (per-version storage path) →
  `ingestion_units` (per-page tickets) → `chunks` / `tables` / `table_cells` /
  `figures` / `warnings`
* `query_logs` (question, answer, route, tokens, latency, refused) +
  `citations` (claim, document, page, table_id, bbox, verified)
* Conventions: PK `<table>_id`, ALL ids bigint identity,
  `created_at/updated_at/deleted_at` trio, soft-delete only
* `chunks.embedding vector(2048)` + HNSW via a **halfvec expression index**
  (plain vector HNSW caps at 2000 dims)

---

## Frontend (spec 07)

* **Library** — upload hero, document rows (status badge pills, compact icon
  actions, live page counts), details expansion (pages, tables with markdown
  preview, warnings, stats)
* **Q&A workspace** — split view: streaming chat left (route badge, degraded
  pill, evidence panel, citation chips, honest refusal styling), PDF viewer
  right (react-pdf, bbox→pixel highlight overlay, jump-to-page, citation
  click = jump to the cited page + gated highlight)
* **Stats / Eval** — the query ledger aggregates + eval-run results
* Design language v3: 15px base, dark #12161c surfaces, solid amber primary,
  tinted badge pills, layered depth, no gradients/emoji
* **Hard UI invariants**: nothing overlaps, truncation with ellipsis, nowrap
  buttons, and below minimum widths layouts **re-flow (stack) — never
  horizontal scroll**

---

## Security model

* `qa_readonly` NOLOGIN role for every generated-SQL statement
* SQL shape guard: a deviating model SELECT degrades to the text path
* File streaming guards: resolved paths must stay inside the storage root
* No secrets in the repo: `.env` holds keys; `.env.example` documents them
* (M1A pending: login, JWT, per-user ownership scoping on documents,
  queries, and chat sessions)

---

## Operations

* Flyway migrations on container start (`V*` versioned + `R__` repeatable;
  DROP-first when a function's return shape changes)
* `docker compose up -d --build` — API :8000, UI :3000, Postgres :**5433**
  (the native Postgres service owns 5432)
* `EMBED_DIM=2048` must match the embedding model AND the `vector(2048)`
  column — the embed client fails fast with actual-vs-expected on mismatch
* First run downloads Docling's models (~10 min, one-time, cached in a volume)

---

## Spec index

| File | Contents |
|---|---|
| 00 | Milestones + three-agent pipeline (coder → reviewer → tester, user as the final gate) |
| 01 | Product requirements |
| 02 | Architecture + response envelope + SSE contract |
| 03 | Data model (16 tables + conventions) |
| 04 | API contract (REST + SSE + file streaming) |
| 05 | Ingestion pipeline + retry/rate-limit rules |
| 06 | Q&A + retrieval (dual path, RRF, refusal protocol) |
| 07 | Frontend (screens + v3 design language + invariants) |
| 08 | UI mockups/design decisions |
| 09 | Milestone checklist + verified-lessons rules |
