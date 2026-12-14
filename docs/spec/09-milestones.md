# 09 — Milestones (build order)

Each milestone has a definition of done. Do not start the next milestone until every box is checked. Boxes are ticked only when demonstrably true against the spec files.

## M0 — Project skeleton
- [ ] Repo layout: `backend/` (FastAPI), `worker/` (Celery), `frontend/` (Next.js), `db/` (Flyway migrations), `docs/`, `docker-compose.yml`, `.env.example`.
- [ ] `docker compose up` starts Postgres (+pgvector ext), Redis, backend, worker, frontend; all healthy.
- [ ] Flyway one-shot container applies migrations on startup: `V__` schema first, then `R__` functions/procedures; backend/worker wait for it.
- [ ] `.env.example` includes `JWT_SECRET`, admin seed credentials, and token lifetimes.
- [ ] `GET /api/health` returns OK from inside compose network.
- Maps to: 02, 03 (migrations run on start).

## M1 — Ingestion happy path
- [ ] Upload endpoint stores PDF, detects pages, creates per-page units, enqueues jobs.
- [ ] Worker runs Docling per page; prose chunks + tables + table_cells + figures stored with provenance (doc, page, bbox).
- [x] Chunks embedded via OpenRouter (batched, paced); HNSW + GIN indexes live.
- [ ] A 10-page EDGAR 10-K processes end-to-end to `ready`.
- Maps to: 05 steps 1–4.

## M1A — Authentication & ownership (applied near the END — user decision)

Runs AFTER M6 and BEFORE M7, so the evaluation suite is written with tokens from day one:
- [x] Migrations: `users`, `refresh_tokens`, `password_resets` (V2) + role alignment and `eval_runs.owner_id` (V9); `owner_id` was already on `documents` (V1/V2) and `query_logs` (V3/V5).
- [x] Register / login / refresh / logout / me endpoints working; JWT guard active on all non-auth endpoints (deps.get_current_user; data routes take it and pass the caller down for scoping). logout-all is DEFERRED.
- [x] Refresh rotation with theft detection: reuse of a revoked token revokes the user's whole token family (sp_auth_refresh_revoke_family).
- [ ] Password reset flow — DEFERRED (the password_resets table exists in V2; the flow is a later item). Email verification likewise deferred.
- [x] Owner scoping: all document/query/stats/eval reads + retry + file streaming are owner-scoped in SQL (the ownership pattern: admin sees all incl. NULL-owned pre-auth rows, users see strictly their own). User-B-cannot-see-A proof: automated test still TO DO (the pattern is uniform — one SQL predicate — so the manual check is a per-route spot test for now).
- [x] Admin via the FIRST-USER-ADMIN bootstrap (application rule — no seeded credentials in git); global stats view = admin role bypass in the scoped reads (`?all=true` NOT implemented — admin sees everything by default).
- [x] Frontend: login/register screens (v3), silent token refresh + retry-once, guard on the (app) group, topbar user + logout; the pre-auth stopgaps removed.
- Maps to: 01 FR5, 03 (users tables + ownership rule), 04 (auth endpoints), 07 (Screen 0).

## M2 — Fault tolerance + update flow
- [ ] Forced failure test: kill worker mid-document → status shows partial progress; restart/resume completes only remaining pages.
- [x] Retry endpoint **LIVE**: re-enqueues failed units (attempts reset — manual override) + resumes rate-limited documents; card flips on dispatch; the pre-staged DocumentCard flip applied (the button is enabled). Owner-scoping lands with M1A. NOTE: the retry endpoint is ALSO the designated recovery path for the "pending unit with no queued message" window (worker died between fail_unit commit and Celery retry publish — documented in R__sp_ingestion.sql).
- [ ] Duplicate guard: identical file (even renamed) → 409, zero processing.
- [ ] Update flow: upload new version → only changed pages reprocess (diff by page_hash); unchanged content reused; removed pages marked; old content soft-deleted (excluded from active queries, kept for citation history); spanning-table neighbor rule works.
- [ ] Rate limiter paced OpenRouter/vision calls; 429 → backoff, no lost pages.
- [ ] Split-table merge attempt + warning rows exist for all 5 warning kinds (at least in tests).
- Maps to: 05 fully, 03 (versions, duplicate guard), 04 (update endpoint), FR1, NFR1, NFR2.

## M3 — Retrieval + Q&A backend
- [ ] Router classifies table/text/both (unit-tested on ≥10 sample questions).
- [ ] Table path: validated read-only SQL over cells; provenance returned.
- [ ] Text path: pgvector + tsvector → RRF merge → reranker (OpenRouter) → top-8.
- [ ] OpenRouter streaming draft with citation markers; refusal protocol implemented.
- [ ] Verification pass drops/repairs unverifiable claims; `query_logs` + `citations` written.
- [ ] SSE contract per 04 works end-to-end (curl-testable).
- Maps to: 06, FR3.

## M4 — Frontend: library
- [ ] Upload + document cards with live status, progress, badges.
- [ ] Details view: page statuses, tables preview, warnings, stats.
- [ ] Retry button functional.
- Maps to: 07 screen 1, FR4 (library half).

## M5 — Frontend: Q&A workspace
- [ ] Split-screen with streaming chat and PDF.js viewer.
- [ ] Evidence panel + route badge states.
- [ ] Citation chips clickable → page jump + bbox highlight overlay.
- [ ] Refusal styling; history loads.
- [ ] REMAINING (explicit, deferred by review NIT 5): prior questions from history (GET /queries) — the chat starts empty per session until this lands. **EXPANDED + DEFERRED (user decision): full chat-session management — `chat_sessions`/`chat_messages` tables, per-document history reload, "New chat" + session list; attaches later (M1A will scope sessions per-user).**
- Maps to: 07 screen 2, FR4 (Q&A half).

## M6 — Stats + evaluation screens
- [ ] `/stats` shows per-document and global metrics.
- [ ] `/stats` and library are owner-scoped; admin can toggle a global view (`?all=true`).
- [ ] `/eval` runs the suite and renders pass/fail with details.
- Maps to: 07 screens 3–4, NFR1.

## M7 — Corpus + evaluation suite (auth is LIVE at this point — all suite calls use tokens)
- [x] 5–15 documents uploaded across EDGAR + PubTabNet + DocVQA; all reach ready/partial with reasons logged.
- [x] 12 eval questions seeded with ground-truth `expected_facts` read manually from the PDFs (bank: backend/eval/questions.json — q12 corrected to "Maria Santos", q4 "36.6").
- [x] Suite runnable IN-APP (M6/M7 integration): the admin Run button executes the bank through the REAL ask flow (admin-gated + confirm-first — ~12 model requests) and persists every graded row to `eval_runs` (sp_eval_runs_import / eval_service). The offline runner (eval_runner.py) keeps its Excel artifact AND posts the same rows to the Eval screen.
- [ ] Suite green: A 3/3, B 3/3, C 3/3, D 3/3 (traps mandatory) — pending the live re-run after the eval-tuning fixes (SQL-gen max_tokens 8000, router signals).
- Maps to: 08, Deliverable 3.

## M8 — Documentation & polish
- [ ] `ARCHITECTURE.md` (root): storage/retrieval trade-offs with failure modes, checkpointing/retry, citation verification, scalability notes.
- [ ] `README.md`: setup (docker compose up), env vars (OpenRouter key, RPM/TPM limits), how to run the eval suite.
- [ ] Full walkthrough from clean clone → upload → ask → citation click works.
- Maps to: Deliverable 2 + 1.

## Development workflow (agreed with user)

**Three-agent quality pipeline** — every feature passes through three roles before it lands:

1. **CODER** — writes the feature per spec: clean, commented, one responsibility per file; self-checks syntax; never commits.
2. **REVIEWER** — reviews the changed files against spec + checklist (correctness, security, architecture, readability); verdict APPROVE / NEEDS_CHANGES with tagged findings; never edits code.
3. **TESTER** — verifies the feature against its acceptance criteria with real evidence (endpoints, DB state, logs); PASS/FAIL per check; never fixes code.

The LEAD coordinates: assigns the task → coder implements → reviewer approves → **USER VISUAL CHECK (mandatory for any UI-facing work — screenshot/live review by the user; nothing UI-facing closes without it)** → tester passes → LEAD commits `feat(scope): …` on `develop` → push. A feature commit exists only after all four gates.

**Branches**
- `main` — stable only: project skeleton + milestone merges. Every commit here is tested and working.
- `develop` — all development happens here; created from `main` right after the skeleton lands.

**Commits**
- One feature = one commit: written, tested, verified working. Untested code is never committed.
- Message format: `feat(scope): …` / `fix(scope): …` / `docs: …` / `test: …` — readable as the project's story (`git log` = progress report).
- At each milestone's end: merge `develop` → `main`, push to GitHub.

**Code style**
- Readable first, clever never — no one-liners that need decoding; no code dumps.
- Deliberate, smart code: optimize only measured hot paths (vector search, highlight math, streaming) and justify the optimization in a comment.
- Comments explain WHY; every file opens with a one-line description of its job.
- One responsibility per file: thin routes, focused services, small components.
- User reviews at every milestone boundary; anything beyond the spec is asked, never decided silently.

## Milestone order rationale

Extraction (M1) is the highest-risk layer — it is deliberately early. Fault tolerance (M2) before Q&A because checkpointing shapes the data model usage. Backend Q&A (M3) before frontend so the UI consumes a stable contract.
