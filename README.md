# PaperTrail — Document ETL & Citation-Verified Q&A

Upload PDFs → per-page extraction (text, tables, figures) → embeddings →
ask questions → **streamed answers where every claim cites its source** —
click a citation and the viewer jumps to the exact page, highlighting the
table or passage that supports it. Questions the documents can't answer get
an **honest refusal**, never an invention.

Built spec-first (`docs/spec/00–09`) through a three-agent pipeline
(coder → reviewer → tester) with the user as the final visual gate.

---

## Quick start

```powershell
docker compose up -d --build     # API :8000 · UI :3000 · Postgres :5433
```

Flyway applies migrations on startup. First run downloads Docling's models
(~10 min, one-time, cached).

Then open **http://localhost:3000** — drag a PDF into the upload zone, wait
for `Ready` (~20–30 s/page), and hit **Open Q&A**.

### Environment (`.env` — see `.env.example`)

| Variable | Notes |
|---|---|
| `OPENROUTER_API_KEY` | Embeddings (+ chat unless overridden) |
| `CHAT_PROVIDER` | `openrouter` (default) or `zai` — Z.ai GLM is a TEMPORARY test override |
| `ZAI_*` | Z.ai base URL / key / model — TEMPORARY, remove with the override |
| `EMBED_DIM` | **Must be 2048** — matches the model and the `vector(2048)` column |
| `RATE_LIMIT_RPM` | Client pacing (default 15/min) |
| `DATABASE_URL` / `REDIS_URL` | Postgres (:5433) / Redis |

---

## Features

- **Ingestion**: per-page checkpointed pipeline (Docling text/tables/figures
  + OCR confidence), duplicate detection (409), live per-page status,
  rate-limit circuit breaker (documents pause, never burn retries), manual
  Retry
- **Tables**: extracted cells with column labels, cross-page merge attempt,
  markdown previews, text-to-SQL over a read-only view
- **Q&A**: hybrid retrieval (vector + keyword → RRF → top 8), streamed
  answers, [n] citation chips (verified flags), honest refusals, PDF viewer
  with jump-and-highlight
- **Security**: generated SQL runs under a NOLOGIN read-only role with a
  timeout; file streaming is traversal-guarded
- **Honesty**: rejections recorded per-unit, refusals over invention, token
  ledger per query

---

## Repository map

```
backend/    FastAPI app (routes → services → db gateway) + Flyway migrations
worker/     Celery ingestion tasks + the quality gate
frontend/   Next.js app (library, Q&A workspace, stats/eval) — v3 design
db/         migrations (V* versioned, R__ repeatable)
docs/spec/  00–09 — the full specification (the law of this repo)
docs/ui-mockups.html    the approved v3 design mockup
tests/      fixtures + generated Excel verification reports
ARCHITECTURE.md         the system map
```

## Development notes

- `RATE_LIMIT_RPM=15` paces OpenRouter at 4s minimum gaps; daily-cap 429s
  pause documents (`rate_limited`) — resume with the Retry button
- `py_compile`/`node --check` catch syntax only — real verification is the
  docker build + the import self-check
- Postgres runs on **5433** (a native Postgres service owns 5432)
- Chat sessions (per-document history + "New chat") are designed and
  deferred — tracked in `docs/spec/09` (M5 checklist)
