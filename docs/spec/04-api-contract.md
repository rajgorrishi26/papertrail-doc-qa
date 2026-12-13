# 04 — API Contract

Base URL: `http://localhost:8000/api`. 

## Response envelope (all endpoints, success AND errors)

Every response — success or error — uses ONE envelope shape:

```json
// success (HTTP 200/202/...)
{ "status": "success", "code": "<operation-code>", "data": { ...payload... } }

// error (HTTP 4xx/5xx)
{ "status": "error", "code": "<error-code>", "message": "<human-readable>", "details": { ...optional... } }
```

- Implemented via `app/api/responses.py` helpers (`ok(code, data)` / `error(code, message, status, details)`) — routes never hand-build JSONResponse.
- Typed exceptions subclass `app/core/errors.py::AppError` (code, message, HTTP status, details); global exception handlers in `main.py` convert them to the error envelope. FastAPI validation errors (422) and unexpected exceptions (500, logged, no stack trace leaked) also produce the envelope.
- Examples: success `{ "status": "success", "code": "document_uploaded", "data": { "document_id": 1, "status": "processing" } }` (status is "processing" because per-page jobs are enqueued immediately after creation — "queued" is a transient pre-enqueue state), error `{ "status": "error", "code": "duplicate_document", "message": "This file is already in your library as a.pdf.", "details": { "existing_document_id": 1, "existing_filename": "a.pdf" } }`.
- **Per-endpoint examples below show the PAYLOAD (the value inside `data`) with each endpoint's operation code** — e.g. POST /documents returns code `document_uploaded` with the payload shown; GET /documents returns code `document_list` with the array as `data`.

All responses JSON unless noted. Errors: see envelope above (`status:"error"` + code + message; `details` optional).

## Authentication

- Every endpoint outside `/auth/*` requires `Authorization: Bearer <access_token>`; missing/invalid/expired → `401`. The frontend attaches the token automatically and silently refreshes ONCE on 401, retrying the original request; a failed refresh clears the session and redirects to `/login` (spec 07).
- Access token: JWT (HS256), ~30-minute life, secret from env — stateless, no DB lookup per request.
- Refresh token: random opaque string, ~14-day life, stored only as a SHA-256 hash, rotated on every use.
- Roles: `admin` / `user` — admin sees ALL rows (including pre-auth NULL-owned ones), users see strictly their own (spec 03 ownership rule).
- The ADMIN BOOTSTRAP is application-level: the FIRST registered account becomes the admin (no seeded credentials in git).
- DEFERRED to a later milestone: `/auth/password-reset/*` (the table exists in V2; the flow is not built) and email verification.

### POST /auth/register — `{email, password, full_name?}` → creates a user (the FIRST registrant becomes `admin`), returns token pair + user. Duplicate email → `409`.
### POST /auth/login — `{email, password}` → `{access_token, refresh_token, user}`. Inactive account → `403`.
### POST /auth/refresh — `{refresh_token}` → new token pair. Rotation: the old token is revoked; presenting an already-revoked token → **all** of that user's tokens are revoked, `401` (theft detection).
### POST /auth/logout — `{refresh_token}` → revokes it.
### GET /auth/me — current user profile (requires the access token).
### DEFERRED: `/auth/logout-all`, `/auth/password-reset/*`, `/admin/users*` (admin user management) — later milestones.

## Documents

### POST /documents — upload
- Request: `multipart/form-data` with `file` (PDF) and optional `source` field.
- Response `202`: `{ "document_id": "...", "status": "queued" }`
- Validates: PDF magic bytes, max size (config, default 100 MB). Creates `documents` row + `pending` ingestion units after page count detection.
- Duplicate guard: SHA-256 of the uploaded bytes is compared against `documents.file_hash` **before any processing**. On match → `409 Conflict` — envelope error with code `duplicate_document`: `{ "status": "error", "code": "duplicate_document", "message": "This file is already in your library as <filename>.", "details": { "existing_document_id": <int>, "existing_filename": "<filename>" } }`. Renamed copies are caught (hash is content-based). Same filename with different content → accepted normally.

### GET /documents — list
- Response `200`: array of
```json
{
  "id": "...", "filename": "10k_2023.pdf", "source": "edgar",
  "status": "processing",
  "pages_done": 12, "pages_total": 50,
  "pages_failed": 1, "warning_count": 2,
  "tokens_used": 4210, "seconds_spent": 183.4,
  "created_at": "..."
}
```

### GET /documents/{id} — detail
- Adds: page-level statuses, extracted tables (id, title, status, dimensions, markdown), warnings (kind, page, message), figures count.

### POST /documents/{id}/retry
- Re-enqueues `failed` units (attempts reset — manual retry = fresh budget) and recovers stuck `processing` units (expired lease); already-`pending` units are re-dispatched but not double-counted. Response `202`: `{ "requeued": N, "dispatched": M }` (dispatched includes already-pending re-sends; the card flips to `processing` when dispatched > 0). Error `409` if the document is currently processing.

### POST /documents/{id}/update — upload a new version (content-level replace)
- Request: `multipart/form-data` with `file` (the updated PDF). Triggered by the **Update** action on a document card — the target document is explicit, never guessed by filename.
- Guards: identical bytes to any stored version → `409 duplicate_document` (zero work). Document currently processing → `409`.
- Behavior: stores new `document_versions` row (`version_no = current + 1`); diffs pages by `page_hash`; enqueues ONLY changed/new pages (plus neighbors of changed pages that participate in cross-page tables); pages absent from the new file are marked `removed` and their content soft-deleted. Old version rows are soft-deleted (kept only for citation history).
- Response `202`:
```json
{ "version": 2, "pages_changed": 3, "pages_unchanged": 46, "pages_removed": 1, "requeued": 3 }
```

### GET /documents/{id}/file
- Streams the original PDF (used by the frontend viewer).

## Queries

### POST /queries — ask (SSE stream)
- Request: `{ "question": "..." }` — optional `"document_id"` (the "do B" decision): present → retrieval + the SQL-generation hint scope to THAT document; absent/null → the whole library (the eval runner's default).
- Response: `text/event-stream`. Event sequence:
  1. `event: meta` → `{ "query_id": "...", "route": "table"|"text"|"both", "degraded": bool, "scoped_to": document_id|null }` — `degraded` = keyword-only retrieval engaged; `scoped_to` echoes the ask's scope.
  2. `event: evidence` → array of evidence items with provenance (id, doc, page, table?) — sent before generation so the UI can show "looking at…" state.
  3. `event: delta` → `{ "text": "..." }` repeated (answer tokens, with inline citation markers like `[1]`).
  4. `event: citations` → final citation list with `verified` flags, `marker` (the `[n]` the model wrote) and bbox regions (post-verification).
  5. `event: done` → `{ "refused": false, "tokens_in": 0, "tokens_out": 0, "latency_ms": 0, "query_id": 42 }` — `query_id` is the stored log id (additive field); `null` only when a pre-meta failure prevented logging.
- Refusal case: `meta` → `evidence` → `delta` with the refusal text → `done` with `"refused": true`.

### GET /queries/{id} — history entry
- Returns stored question, answer, citations, stats.

### GET /queries — recent list (paged)

## Stats

### GET /stats
- Per document: tokens, seconds, failures, warning counts.
- Global: total queries, refused count, avg latency, tokens by day.

## Evaluation

### POST /eval/run
- Runs all `eval_questions` through the API internally. Response `202` with `run_id`.
### GET /eval/runs/{run_id}
- Per-question results: category, passed, detail (expected vs actual, citations checked).

## Frontend-facing file serving

- `GET /documents/{id}/figures/{figure_id}` — extracted image.
- Original PDF + bbox overlays drive the viewer; no server-side page rendering needed.

## Conventions

- IDs are `bigint` integers (identity PKs), serialized as integers in JSON.
- All list endpoints accept `?limit=&offset=`.
- Documents, queries and stats are scoped to the authenticated user (`owner_id`); admins may pass `?all=true` for a global view.
- SSE stream must end with `done` even on internal error (error event replaces delta, then `done`).
