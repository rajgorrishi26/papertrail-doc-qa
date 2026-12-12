# 05 — Ingestion Pipeline (checkpointed)

## Stage diagram

```
Upload → validate PDF → hash check (SHA-256; duplicate → 409, zero processing) → count pages (fail fast on corrupt PDF) → store file → register document + per-page units
      → create documents row (status=queued)
      → create ingestion_units: one per page (status=pending)
      → enqueue page jobs to Redis
      → document.status = processing

Worker, per page job:
  1. claim unit (status=processing, attempts+1)
  2. Docling on that page:
       - text blocks (reading order) + bbox
       - tables (grid) + confidence + bbox
       - figures/images + bbox + caption detection
       - scanned-page detection → OCR fallback (Docling OCR)
  3. store results:
       - prose → chunk rows (grouped to ~300–500 tokens, bbox of first block kept)
       - tables → tables + table_cells rows (numeric parsing per cell)
       - figures → figures rows (+ image files under storage/)
   4. embed chunk contents (OpenRouter embedding model, batched) → update embedding column
  5. cross-page table merge attempt:
       - if a page's last table and next page's first table share header/continuation
         signals → merge into one tables row spanning page_start..page_end
       - if merge fails → keep both, insert warning(kind=split_table)
  6. quality gate:
       - OCR confidence < threshold → warning(low_confidence_ocr)
       - empty page / total parse failure → warning(unparseable_section)
  7. mark unit done (or failed with error)
  8. when all units of a document are terminal:
       all done → document.status = ready
       any failed → document.status = partial (or failed if none succeeded)
```

## Checkpointing rules

- The unit of work is **one page**. Completion is persisted per page — crash-safe by construction.
- Retry enqueues only `pending`/`failed` units. Completed pages are never re-run.
- Re-running a page **replaces** that page's outputs (idempotent): delete chunks/tables/cells/figures/warnings for that page, then insert fresh.
- `attempts` max 3, exponential backoff (e.g., 10s → 60s → 300s). After max attempts the unit stays `failed`.

## Rate-limit & pacing rules

- All OpenRouter calls go through a token-bucket limiter (RPM/TPM from env config).
- HTTP 429 or timeout → retryable error → backoff; the page job survives.
- **Daily-cap circuit breaker (M3-F2.6):** a 429 with `X-RateLimit-Remaining: 0` is NOT retried — the worker pauses the whole document (`status = 'rate_limited'`, a PAUSE never an error), records the 429 on the tripped unit, and leaves remaining units pending. **NO auto-resume (user decision):** the document waits for the user's manual **Retry** (the library button / the retry endpoint) — the only resume path.
- Vision model is used only when a page is scanned or has figures needing description — this minimizes API usage.
- Embeddings go through OpenRouter (`nemotron-3.5-embed-1b:free`): all chunks of a page are embedded in ONE batched request, and a page is embedded again only when its content hash actually changed (version-diff reuse).
- Per-page token/time usage is accumulated into `documents` (and logged).

## No-silent-loss rules (mapping to warnings)

| Situation | Action |
|---|---|
| Table continues to next page, merge fails | warning `split_table`; both tables kept, marked `partial` |
| OCR mean confidence below threshold | warning `low_confidence_ocr` on page |
| Page yields no extractable content | warning `unparseable_section`; unit still `done` (page processed, content genuinely absent) |
| Figure has no caption | warning `figure_without_caption` |
| Cell non-numeric where column is numeric | keep value_text, value_numeric NULL; not an error |

## Update flow (versioned, content-level replace)

Trigger: the **Update** action on a document card — target document is explicit, never guessed from filenames.

```
1. Identical-bytes guard: hash matches any stored version → 409, zero work
2. Store new document_versions row (version_no = current + 1); keep old PDF on disk
3. Extract normalized text per page of the new file → page_hash
4. Diff against current version's page hashes:
     unchanged page  → reuse existing chunks/tables/cells untouched (zero cost)
     changed/new page→ enqueue ingestion unit for that version
     removed page    → mark pages.status = removed; content soft-deleted
5. Spanning-table rule: if a changed page participates in a cross-page table,
   its neighbor page is reprocessed too, so the merged table is rebuilt whole
6. Process changed pages as usual (Docling → store → embed) under the new version_no
7. Soft delete: superseded version's rows keep their version_no but are excluded
   from ALL active queries (retrieval, library, stats). They exist only so
   historical citations still verify and highlight against their kept PDF file.
8. documents.current_version += 1 when all update units reach a terminal state
```

- Update progress is visible: "Updating — 3/50 pages changed, reprocessing…".
- Update uses the same checkpoint/retry/backoff machinery as first ingestion.
- Mixed version content never appears in one answer: evidence only reads current-version rows.

## Definition of done (per document)

- Every ingestion unit terminal (`done` or `failed` after max attempts).
- Every warning row visible in the UI detail view.
- `documents` row carries accurate totals (pages, tokens, seconds).
