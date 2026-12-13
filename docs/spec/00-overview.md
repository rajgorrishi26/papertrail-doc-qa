# 00 — Overview

## What we are building (one page, plain words)

A web application where a user uploads messy, multi-page PDF documents (financial reports, table-heavy document images, scanned pages). The system reads those documents in the background, stores the content smartly, and then answers questions in plain English.

Two iron rules:

1. **Every fact and number in an answer carries a citation** — exact document, page, and table/region. Clicking it opens that page and highlights the exact spot.
2. **If the documents do not contain the answer, the system refuses** — it never guesses.

## Strategy (decided)

Hybrid data modeling:

- **Numbers** (tables) → stored as real structured tables; answered by exact lookup.
- **Stories** (prose) → stored as text chunks; answered by meaning + keyword search.
- **Provenance layer** → every stored item carries `document_id + page_number + region (bbox)`, so citations, verification, and highlighting work the same on both paths.

Rationale and trade-offs live in `ARCHITECTURE.md` (project root, deliverable).

## Tech stack (decided)

| Layer | Choice |
|---|---|
| Backend | Python + FastAPI |
| Database | Postgres + pgvector (vectors) + tsvector (keyword search) |
| Data access | psycopg pool + `execute_query(kind, name, params)` gateway — no ORM; Flyway-managed functions/procedures |
| Extraction | Docling (text, tables, figures, OCR fallback, page+bbox provenance) |
| AI (all via OpenRouter) | free models verified live: `nvidia/nemotron-3.5-super-vl:free` (chat+vision), `nvidia/nemotron-3.5-embed-1b:free` (embeddings, 2048-dim truncatable → we use 1024), `nvidia/nemotron-3.5-rerank-8b:free` (reranker) |
| Embeddings | OpenRouter embedding model — batched per page, paced, never re-embedded unless page content changed |
| Background jobs | Celery + Redis |
| Frontend | Next.js + Tailwind + PDF.js (react-pdf) |
| Streaming | SSE |
| Local run | Docker Compose |
| Testing | pytest (evaluation suite = Deliverable 3) |

## Decisions locked with the user

- Run **locally first**; live deployment optional and not blocking.
- Test corpus: **mix of all three** public datasets (SEC EDGAR 10-Ks, PubTabNet, DocVQA).
- AI provider: user's **OpenRouter** account (free models, rate-limit aware).
- **Full auth system** (users, JWT + refresh tokens with theft detection, ownership scoping, admin role, password reset) — added by user decision, beyond assignment scope; scheduled as milestone M1A.
- **Metadata-filtered retrieval — considered and declined** by user decision: no metadata label column, no filter-first rule, no confidence floor. Retrieval searches all active documents (scope = ownership + current version + not soft-deleted). Revisit only if the corpus grows large.
- **Data access: no ORM** — reads via `fn_*` Postgres functions, writes via `sp_*` procedures, single gateway `execute_query(kind, name, params)` called only by services; Flyway versions schema (`V__`) and logic (`R__` repeatable).
- **Single monorepo** (`papertrail-doc-qa`): `backend/`, `worker/`, `frontend/`, `db/`, `docs/` as siblings — FE↔BE decoupled by the HTTP contract (04) only; splitting into separate repos later stays a mechanical chore.

## Spec file map

- `01-requirements.md` — what must be true when we finish
- `02-architecture.md` — components and data flow
- `03-data-model.md` — every database table
- `04-api-contract.md` — every endpoint
- `05-ingestion-pipeline.md` — how a document gets processed
- `06-qa-retrieval.md` — how a question gets answered
- `07-frontend-spec.md` — every screen and interaction
- `08-evaluation-plan.md` — the test questions and pass rules
- `09-milestones.md` — build order and definition of done

## Ground rules (apply to everything)

- Free-tier APIs only; all requests are rate-limit aware and logged.
- Nothing is ever silently dropped: every parse problem becomes a visible flag.
- No code feature ships unless its spec item is checked.
- Code style: readable first, clever never — no code dumps. Write deliberately; optimize only where it matters (measured hot paths), and say so in a comment. Every file opens with a one-line job description; comments explain why.
