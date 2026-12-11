# 01 — Requirements & Acceptance Criteria

Each item has checkboxes. A checkbox may be ticked only when it is demonstrably true.

## FR1 — Resilient Document Ingestion (ETL)

- [ ] Accept multi-page PDF uploads (tested up to 50+ pages) with mixed content: multi-column text, complex tables, embedded charts/figures, scanned pages.
- [ ] Ingestion runs asynchronously: the API responds immediately after upload; processing happens in background workers.
- [ ] Progress is visible per document: "Processing — page 12/50".
- [ ] Work is checkpointed per page: progress saved after every page.
- [ ] On failure (timeout, rate limit, parse error), the failed page is marked `failed` with the error; all completed pages stay done.
- [ ] Retry processes **only** pending/failed pages — never re-runs completed pages from scratch.
- [ ] Retries use exponential backoff with a maximum of 3 attempts per page.

## FR2 — Data Modeling & Retrieval (decided: Hybrid)

- [ ] Tables are stored structurally (cells with row/column identity and numeric values).
- [ ] Prose is stored as chunks with embeddings (meaning search) and full-text index (keyword search).
- [ ] Every stored item (chunk, table, cell, figure) carries `document_id`, `page_number`, and a region/bbox where applicable.
- [ ] A router picks the path per question: tables, text, or both.
- [ ] Justification with failure modes is written in `ARCHITECTURE.md`.

## FR3 — Citation-Verified Q&A

- [ ] Natural-language questions across one or many uploaded documents.
- [ ] Every factual claim and number in an answer carries a citation: document, page, and table/region.
- [ ] Answer streams to the screen token by token (SSE).
- [ ] Every citation is verified against stored evidence **before** being shown; unverifiable claims are dropped or the claim is removed.
- [ ] Refusal: if evidence is missing or insufficient, the system explicitly says it cannot answer. Refusals never contain invented facts.
- [ ] Trap questions (answer not in corpus) are refused — automated test exists.

## FR4 — Interactive Frontend

- [ ] Document library: list of documents with status (queued / processing x/y pages / ready / partial / failed), page count, warning badges, and retry control.
- [ ] Extracted tables are viewable per document.
- [ ] Split-screen Q&A: answer streams on one side; embedded PDF viewer on the other.
- [ ] Clicking an inline citation jumps the viewer to the cited page and highlights the cited region (bbox rectangle) or table.
- [ ] Processing failures are visible with a retry action.

## FR5 — Authentication & Multi-User Isolation (added by user decision, beyond assignment scope)

- [ ] Users register and log in; passwords stored as bcrypt hashes, never plain text.
- [ ] API accepts JWT access tokens (short-lived, stateless); refresh tokens (long-lived, stored hashed) renew them silently.
- [ ] Refresh-token rotation with theft detection: reuse of a revoked token revokes all tokens of that user.
- [ ] Every document and question is owned: only the owner (or an admin) can see, query, update, retry, or delete it; child rows inherit protection through their document.
- [ ] Password reset flow: single-use token (dev mode returns it in the response; no email service locally).
- [ ] Logout and logout-everywhere revoke refresh tokens immediately.
- [ ] Admin: seeded from env, can list users, change roles, deactivate accounts, and view global stats.

## NFR1 — Rate-Limit & Cost Awareness

- [ ] All LLM/embedding-heavy operations run on free-tier APIs or local models.
- [ ] Worker paces OpenRouter requests within configurable RPM/TPM limits (queue + backoff on 429).
- [ ] Token usage, processing time, and failure counts are recorded **per document** and **per query**.
- [ ] A stats view/dashboard shows these numbers.

## NFR2 — No Silent Data Loss

- [ ] Tables split across page breaks: merge attempted; if it fails, flagged (`partial`) in UI and logs.
- [ ] Low-confidence OCR results are flagged, not discarded.
- [ ] Unparseable sections produce a visible warning badge and a log entry.
- [ ] Zero code path deletes extracted content without logging it.

## NFR3 — Scalability (design-level, written in ARCHITECTURE.md)

- [ ] Written explanation: how N ingestion workers scale horizontally (queue-based, per-page units).
- [ ] Written explanation: why query latency stays predictable as the corpus grows (indexed lookups, bounded top-k, cached embeddings).

## Deliverables mapping

| Deliverable | Satisfied by |
|---|---|
| Working application (local) | Full system runs via `docker compose up` |
| `ARCHITECTURE.md` | Trade-offs, checkpointing, retry, citation verification explained |
| Evaluation suite (10+ questions, automated pass/fail) | `08-evaluation-plan.md` + pytest harness |
