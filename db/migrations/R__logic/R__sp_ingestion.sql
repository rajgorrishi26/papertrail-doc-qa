-- ============================================================================
-- R__sp_ingestion — repeatable migration: write procedures for the per-page
-- ingestion pipeline (spec 05) + one small read function.
--
-- The worker task (worker/tasks/process_page.py) drives these through the
-- gateway:
--   claim unit → extract (Python/Docling) → store page → complete → finalize
--
-- WHY procedures for the whole write path: each one is a single transaction,
-- so page storage is atomic — a crash mid-store leaves either the old page
-- content or the new one, never a half-written mix (checkpoint rule, spec 05).
--
-- PARAM TYPE RULE (learned from a live UndefinedFunction crash): any
-- procedure/function parameter that RECEIVES a Python float MUST be
-- double precision — psycopg3 dumps Python floats as float8, and Postgres
-- 16+ no longer casts float8→float4 implicitly, so a `real` param makes
-- the whole CALL fail to resolve ("function ... does not exist"). Python
-- ints (int2/int4/int8 by magnitude) and bools cast implicitly; str→text
-- and JSON payloads→jsonb are safe. Audit every new float param against this.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- One-shot read: which file does this document version live in?
-- The worker needs the storage_path to load PDF bytes; there was no read
-- function exposing document_versions yet, so this lives here next to the
-- ingestion logic that consumes it.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_ingestion_get_version_file(
    p_document_id bigint,
    p_version_no  integer
)
RETURNS TABLE (
    document_id  bigint,
    version_no   integer,
    storage_path text,
    filename     text
)
LANGUAGE sql
STABLE
AS $$
    SELECT dv.document_id, dv.version_no, dv.storage_path, d.filename
    FROM document_versions dv
    JOIN documents d ON d.document_id = dv.document_id
    WHERE dv.document_id = p_document_id
      AND dv.version_no  = p_version_no
      AND dv.deleted_at IS NULL
      AND d.deleted_at  IS NULL;
$$;

-- ----------------------------------------------------------------------------
-- Atomic unit claim (spec 05 "Unit claiming is atomic ... no double
-- processing"). The UPDATE's WHERE clause IS the lock: only a claimable
-- unit transitions to 'processing', and the row update itself serializes
-- concurrent workers. attempts+1 + started_at are stamped on the SAME
-- statement, so the claim and the retry accounting can never drift apart.
--
-- Claimable = 'pending', 'failed' with attempts left, OR a 'processing'
-- unit whose LEASE expired. The lease (15 min >> any sane page extraction)
-- rescues pages whose worker died mid-extraction — but it only makes the
-- unit CLAIMABLE: actual recovery still needs a task delivery, i.e. M2's
-- retry endpoint or an operator re-dispatch (a dead worker delivers nothing
-- by itself). NOTE: lease reclaims can push attempts past 3 — recovery is
-- not a retry; the attempts cap governs 'failed'-status retries only.
-- SAFETY: a live claim is never stolen (real extractions finish well inside
-- the lease), and even the pathological stolen-while-running case is
-- harmless — sp_ingestion_store_page is idempotent, so the second write
-- replaces the first: wasted work, zero corruption.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_ingestion_claim_unit(
    p_document_id bigint,
    p_version_no  integer,
    p_page_number integer,
    INOUT p_claimed  boolean DEFAULT NULL,   -- true = we own this page now
    INOUT p_attempts integer DEFAULT NULL    -- attempt number AFTER the +1
)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE ingestion_units
       SET status = 'processing',
           attempts = attempts + 1,
           started_at = now()
     WHERE document_id = p_document_id
       AND version_no  = p_version_no
       AND unit_type   = 'page'
       AND unit_key    = p_page_number
       AND deleted_at IS NULL
       AND (status = 'pending'
            OR (status = 'failed' AND attempts < 3)   -- max 3 (spec 05)
            OR (status = 'processing'                 -- expired lease = dead worker
                -- THE 15-MINUTE LEASE IS DEFINED HERE. It must match in
                -- fn_ingestion_retryable_units and sp_ingestion_retry_document —
                -- drift means retry and claim disagree about stuck-ness.
                AND started_at < now() - interval '15 minutes'))
    RETURNING attempts INTO p_attempts;

    p_claimed := FOUND;
END;
$$;

-- ----------------------------------------------------------------------------
-- Mirror the pipeline state onto the document card (queued → processing →
-- ready/partial/failed). Finalize (below) computes terminal states; this
-- procedure just sets the interim ones.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_ingestion_set_document_status(
    p_document_id bigint,
    p_status      text
)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE documents
       SET status = p_status
     WHERE document_id = p_document_id
       AND deleted_at IS NULL;
END;
$$;

-- ----------------------------------------------------------------------------
-- Store one page's extraction, IDEMPOTENTLY (spec 05: "Re-running a page
-- replaces that page's outputs, never duplicates"). Everything happens in
-- THIS transaction: delete the page's old chunks/tables(+cells)/figures/
-- warnings, upsert the pages row, then insert the fresh content from the
-- JSON payloads the Python side built with json.dumps.
--
-- Payload shapes (parsed with ::jsonb):
--   p_chunks   {"chunks":[{"content","kind","bbox":{x,y,w,h}|null,"confidence",
--                          "embedding":[floats]}]}
--   p_tables   {"tables":[{"title","page_start","page_end","n_rows","n_cols",
--                         "markdown","status","confidence","warning",
--                         "cells":[{"row_index","col_index","column_name",
--                                   "value_text","value_numeric","page_number"}]}]}
--   p_figures  {"figures":[{"bbox":{...}|null,"file_path","caption"}]}
--   p_warnings [{"kind","message","page_number"}]
--
-- p_tokens_used: OpenRouter usage reported for THIS page's embedding call —
-- accumulated into documents.tokens_used in the same transaction (NFR1).
--
-- NOTE: warnings has no version_no column (spec 03) — replace-by page is
-- correct for v1 ingestion; the M2 update flow re-checks this rule.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_ingestion_store_page(
    p_document_id    bigint,
    p_version_no     integer,
    p_page_number    integer,
    p_page_hash      text,
    p_is_scanned     boolean,
    p_ocr_confidence double precision,  -- Docling ocr_score; NULL when not OCR'd (float8 per header rule)
    p_tokens_used    integer,  -- OpenRouter tokens for this page's embedding call
    p_chunks         text,     -- JSON string (gateway params are text on the wire)
    p_tables         text,
    p_figures        text,
    p_warnings       text
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_table_id  bigint;
    v_chunks    jsonb;
    v_tables    jsonb;
    v_figures   jsonb;
    v_warnings  jsonb;
    tbl         jsonb;
    cell        jsonb;
    item        jsonb;
BEGIN
    -- JSON null ≠ SQL NULL: payloads use null for "no value" (bbox, title,
    -- column_name, value_numeric…). jsonb_strip_nulls removes those keys, so
    -- every item->'key' below yields an honest SQL NULL instead of a JSON
    -- null literal — which would silently break future "bbox IS NULL" checks.
    v_chunks   := jsonb_strip_nulls(p_chunks::jsonb)->'chunks';
    v_tables   := jsonb_strip_nulls(p_tables::jsonb)->'tables';
    v_figures  := jsonb_strip_nulls(p_figures::jsonb)->'figures';
    v_warnings := jsonb_strip_nulls(p_warnings::jsonb);

    -- 1) Idempotent replace: clear THIS page's previous outputs first.
    DELETE FROM table_cells
     WHERE table_id IN (
        SELECT t.table_id
          FROM tables t
         WHERE t.document_id = p_document_id
           AND t.version_no  = p_version_no
           AND t.page_start  = p_page_number
           AND t.deleted_at IS NULL
     );

    DELETE FROM chunks
     WHERE document_id = p_document_id
       AND version_no  = p_version_no
       AND page_number = p_page_number
       AND deleted_at IS NULL;

    DELETE FROM tables
     WHERE document_id = p_document_id
       AND version_no  = p_version_no
       AND page_start  = p_page_number
       AND deleted_at IS NULL;

    DELETE FROM figures
     WHERE document_id = p_document_id
       AND version_no  = p_version_no
       AND page_number = p_page_number
       AND deleted_at IS NULL;

    DELETE FROM warnings
     WHERE document_id = p_document_id
       AND page_number = p_page_number
       AND deleted_at IS NULL;

    -- 2) Upsert the pages row (checkpoint ledger): the UNIQUE
    --    (document_id, version_no, page_number) makes this an insert-or-replace.
    INSERT INTO pages (document_id, version_no, page_number, page_hash,
                       is_scanned, ocr_confidence, status, has_warnings, last_error)
    VALUES (p_document_id, p_version_no, p_page_number, p_page_hash,
            p_is_scanned, p_ocr_confidence, 'done',
            jsonb_array_length(p_warnings::jsonb) > 0,
            NULL)
    ON CONFLICT (document_id, version_no, page_number)
    DO UPDATE SET page_hash       = EXCLUDED.page_hash,
                  is_scanned      = EXCLUDED.is_scanned,
                  ocr_confidence  = EXCLUDED.ocr_confidence,
                  status          = 'done',
                  has_warnings    = EXCLUDED.has_warnings,
                  last_error      = NULL;

    -- 3) Prose chunks. The embedding arrives as a JSON float array; pgvector
    --    accepts exactly that array's text form ('[0.1,0.2,…]'), so the cast
    --    is direct — and the vector(2048) column (V4) enforces the dimension.
    --    Chunks WITHOUT an embedding key (post jsonb_strip_nulls) would get
    --    SQL NULL — the task guarantees embeddings and never stores without.
    FOR item IN SELECT * FROM jsonb_array_elements(v_chunks)
    LOOP
        INSERT INTO chunks (document_id, version_no, page_number, kind,
                            content, embedding, bbox, confidence)
        VALUES (p_document_id, p_version_no, p_page_number,
                COALESCE(item->>'kind', 'prose'),
                item->>'content',
                (item->'embedding')::text::vector,
                item->'bbox',               -- {x,y,w,h} or SQL NULL (nulls stripped)
                (item->>'confidence')::real);
    END LOOP;

    -- 4) Tables + their cells (two-level: table row, then its cell grid).
    FOR tbl IN SELECT * FROM jsonb_array_elements(v_tables)
    LOOP
        INSERT INTO tables (document_id, version_no, title, page_start,
                            page_end, n_rows, n_cols, markdown, status,
                            confidence, warning)
        VALUES (p_document_id, p_version_no,
                tbl->>'title',
                COALESCE((tbl->>'page_start')::int, p_page_number),
                COALESCE((tbl->>'page_end')::int, p_page_number),
                (tbl->>'n_rows')::int,
                (tbl->>'n_cols')::int,
                tbl->>'markdown',
                COALESCE(tbl->>'status', 'parsed'),
                COALESCE((tbl->>'confidence')::real, 1.0),
                tbl->>'warning')
        RETURNING table_id INTO v_table_id;

        FOR cell IN SELECT * FROM jsonb_array_elements(tbl->'cells')
        LOOP
            INSERT INTO table_cells (table_id, row_index, col_index,
                                     column_name, value_text, value_numeric,
                                     page_number)
            VALUES (v_table_id,
                    (cell->>'row_index')::int,
                    (cell->>'col_index')::int,
                    cell->>'column_name',
                    cell->>'value_text',
                    (cell->>'value_numeric')::numeric,  -- NULL when not numeric (spec 05)
                    COALESCE((cell->>'page_number')::int, p_page_number));
        END LOOP;
    END LOOP;

    -- 5) Figures (bbox + relative file path written by the task).
    FOR item IN SELECT * FROM jsonb_array_elements(v_figures)
    LOOP
        INSERT INTO figures (document_id, version_no, page_number, bbox,
                             file_path, caption)
        VALUES (p_document_id, p_version_no, p_page_number,
                item->'bbox',
                item->>'file_path',
                item->>'caption');
    END LOOP;

    -- 6) Warnings — the honesty ledger (NFR2: nothing silently dropped).
    FOR item IN SELECT * FROM jsonb_array_elements(v_warnings)
    LOOP
        INSERT INTO warnings (document_id, page_number, kind, message)
        VALUES (p_document_id,
                COALESCE((item->>'page_number')::int, p_page_number),
                item->>'kind',
                item->>'message');
    END LOOP;

    -- 7) Token ledger: this page's OpenRouter usage lands in the same
    --    transaction as the content it paid for (NFR1 — per-document totals).
    UPDATE documents
       SET tokens_used = tokens_used + COALESCE(p_tokens_used, 0)
     WHERE document_id = p_document_id
       AND deleted_at IS NULL;
END;
$$;

-- ----------------------------------------------------------------------------
-- Mark a page unit done. Called after store_page committed successfully.
-- p_elapsed_seconds: wall-clock time this attempt took — NFR1 wants per-
-- document processing time, accumulated on EVERY attempt (success and
-- failure alike), so the cost ledger never shows a free lunch.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_ingestion_complete_unit(
    p_document_id     bigint,
    p_version_no      integer,
    p_page_number     integer,
    p_elapsed_seconds double precision   -- float8 per header rule (Python float)
)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE ingestion_units
       SET status = 'done',
           finished_at = now()
     WHERE document_id = p_document_id
       AND version_no  = p_version_no
       AND unit_type   = 'page'
       AND unit_key    = p_page_number
       AND deleted_at IS NULL;

    UPDATE documents
       SET seconds_spent = seconds_spent + p_elapsed_seconds
     WHERE document_id = p_document_id
       AND deleted_at IS NULL;
END;
$$;

-- ----------------------------------------------------------------------------
-- Record a page failure. p_retryable=true puts the unit BACK to 'pending'
-- (so a fresh claim can pick it up) UNLESS attempts are exhausted; the task
-- reads the resulting status and decides whether to schedule the retry.
-- WHY the status lives here: the DB is the checkpoint — a crashed worker
-- between "record failure" and "re-enqueue" still leaves a consistent unit.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_ingestion_fail_unit(
    p_document_id     bigint,
    p_version_no      integer,
    p_page_number     integer,
    p_error           text,
    p_retryable       boolean,
    p_elapsed_seconds double precision,   -- float8 per header rule (Python float)
    INOUT p_unit_status text DEFAULT NULL,   -- 'pending' = will be retried
    INOUT p_attempts    integer DEFAULT NULL
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_max_attempts constant integer := 3;    -- spec 05: attempts max 3
BEGIN
    UPDATE ingestion_units
       SET status      = CASE
                WHEN p_retryable AND attempts < v_max_attempts THEN 'pending'
                ELSE 'failed'
            END,
           error       = left(p_error, 2000),   -- keep the ledger readable
           finished_at = CASE
                WHEN p_retryable AND attempts < v_max_attempts THEN NULL
                ELSE now()
            END
     WHERE document_id = p_document_id
       AND version_no  = p_version_no
       AND unit_type   = 'page'
       AND unit_key    = p_page_number
       AND deleted_at IS NULL
    RETURNING status, attempts INTO p_unit_status, p_attempts;

    UPDATE documents
       SET seconds_spent = seconds_spent + p_elapsed_seconds
     WHERE document_id = p_document_id
       AND deleted_at IS NULL;
END;
$$;

-- ----------------------------------------------------------------------------
-- Retry support (spec 04 POST /documents/{id}/retry): the units a manual
-- retry may dispatch — 'pending' (already queued; harmless re-dispatch, the
-- atomic claim absorbs duplicates), 'failed' (fresh budget via the retry
-- procedure), or 'processing' with an EXPIRED lease (the stuck-unit recovery
-- path, spec 09). Live-lease 'processing' rows are EXCLUDED — the route
-- turns their presence into a 409 (spec 04: document currently processing).
-- OWNER-SCOPED (M1A, ownership pattern — see fn_documents_list); the join to
-- documents carries the check so foreign documents yield NO rows.
-- DROP-first: the M1A addendum changed the SIGNATURE (owner params added).
-- ----------------------------------------------------------------------------
DROP FUNCTION IF EXISTS fn_ingestion_retryable_units(p_document_id bigint);

CREATE OR REPLACE FUNCTION fn_ingestion_retryable_units(
    p_document_id bigint,
    p_owner_id    bigint,
    p_is_admin    boolean
)
RETURNS TABLE (
    unit_key      integer,
    status        text,
    lease_expired boolean
)
LANGUAGE sql
STABLE
AS $$
    SELECT iu.unit_key,
           iu.status,
           -- Lease value MUST match sp_ingestion_claim_unit's (drift means
           -- retry and claim disagree about stuck-ness).
           iu.status = 'processing'
               AND iu.started_at < now() - interval '15 minutes' AS lease_expired
    FROM ingestion_units iu
    JOIN documents d ON d.document_id = iu.document_id
    WHERE iu.document_id = p_document_id
      AND iu.version_no  = d.current_version
      AND iu.unit_type   = 'page'
      AND iu.deleted_at IS NULL
      AND d.deleted_at  IS NULL
      AND (p_is_admin OR d.owner_id = p_owner_id)   -- ownership pattern
      AND (iu.status IN ('pending', 'failed')
           OR (iu.status = 'processing'
               AND iu.started_at < now() - interval '15 minutes'));
$$;

-- ----------------------------------------------------------------------------
-- Split-table merge support (spec 05 step 5): the two candidate tables for
-- page N's continuation check — the table ENDING on the previous page and
-- THIS page's FIRST table. slot='prev'/'current'; missing slot → no row.
-- 'prev' keys on page_end = N-1 (review SF2): multi-table pages pick the
-- table that actually ends there (table_id DESC breaks ties), and 3-page
-- chains stay visible — a merged table's page_end extends, so page N+1
-- finds it; keying on page_start = N-1 would hide merged tables.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_ingestion_neighbor_tables(
    p_document_id bigint,
    p_version_no  integer,
    p_page_number integer
)
RETURNS TABLE (
    slot      text,
    table_id  bigint,
    n_cols    integer,
    page_start integer,
    page_end  integer,
    status    text
)
LANGUAGE sql
STABLE
AS $$
    (SELECT 'prev'::text AS slot,
            t.table_id, t.n_cols, t.page_start, t.page_end, t.status
       FROM tables t
      WHERE t.document_id = p_document_id
        AND t.version_no  = p_version_no
        AND t.page_end    = p_page_number - 1
        AND t.deleted_at IS NULL
      ORDER BY t.table_id DESC
      LIMIT 1)
    UNION ALL
    (SELECT 'current'::text,
            t.table_id, t.n_cols, t.page_start, t.page_end, t.status
       FROM tables t
      WHERE t.document_id = p_document_id
        AND t.version_no  = p_version_no
        AND t.page_start  = p_page_number
        AND t.deleted_at IS NULL
      ORDER BY t.table_id
      LIMIT 1);
$$;

-- ----------------------------------------------------------------------------
-- Budget circuit breaker (M3-F2.6, spec 05 rate-limit rules): ONE daily-cap
-- 429 pauses the WHOLE document instead of burning a doomed retry per page.
--   * THIS unit (mid-embed when the breaker tripped) → back to 'pending'
--     with the 429 recorded (NFR2: the error stays visible per-unit, nothing
--     dropped); the resume wake picks it up as-is.
--   * Remaining pending units stay pending (no wasted dispatch).
--   * The card → 'rate_limited': a PAUSE, never an error-red — done units
--     are untouched and finalize still completes the document later.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_ingestion_circuit_break(
    p_document_id bigint,
    p_version_no  integer,
    p_page_number integer,
    p_message     text
)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE ingestion_units
       SET status      = 'pending',
           error       = left(p_message, 2000),
           started_at  = NULL,
           finished_at = NULL
     WHERE document_id = p_document_id
       AND version_no  = p_version_no
       AND unit_type   = 'page'
       AND unit_key    = p_page_number
       AND deleted_at IS NULL;

    UPDATE documents
       SET status = 'rate_limited'
     WHERE document_id = p_document_id
       AND deleted_at IS NULL;
END;
$$;

-- Status probe for the page-job circuit check: sibling jobs of a paused
-- document must no-op WITHOUT claiming (their pages stay pending, no waste).
CREATE OR REPLACE FUNCTION fn_ingestion_document_status(p_document_id bigint)
RETURNS TABLE (
    document_id bigint,
    status      text
)
LANGUAGE sql
STABLE
AS $$
    SELECT d.document_id, d.status
      FROM documents d
     WHERE d.document_id = p_document_id
       AND d.deleted_at IS NULL;
$$;

-- Auto-resume wake (M3-F2.6): the pending units of PAUSED documents. The
-- resume task flips each affected card back to 'processing' and re-dispatches
-- these jobs; if the budget is still exhausted, the breaker re-pauses —
-- a self-healing loop bounded by the wake cadence (15 min).
CREATE OR REPLACE FUNCTION fn_ingestion_rate_limited_units()
RETURNS TABLE (
    document_id bigint,
    version_no  integer,
    unit_key    integer
)
LANGUAGE sql
STABLE
AS $$
    SELECT iu.document_id, iu.version_no, iu.unit_key
      FROM ingestion_units iu
      JOIN documents d ON d.document_id = iu.document_id
     WHERE d.status = 'rate_limited'
       AND d.deleted_at IS NULL
       AND iu.status = 'pending'
       AND iu.deleted_at IS NULL
     ORDER BY iu.document_id, iu.unit_key;
$$;

-- ----------------------------------------------------------------------------
-- Terminal-state rollup (spec 05 step 8): only acts when EVERY page unit of
-- this document version is terminal. all done → 'ready'; any failed →
-- 'partial' (or 'failed' if NOTHING succeeded). Safe to call after every
-- completion — it no-ops while work is outstanding.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_ingestion_finalize_document(
    p_document_id bigint,
    p_version_no  integer,
    INOUT p_final_status text DEFAULT NULL   -- NULL = not terminal yet
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_done    integer;
    v_failed  integer;
    v_total   integer;
BEGIN
    SELECT count(*),
           count(*) FILTER (WHERE status = 'done'),
           count(*) FILTER (WHERE status = 'failed')
      INTO v_total, v_done, v_failed
      FROM ingestion_units
     WHERE document_id = p_document_id
       AND version_no  = p_version_no
       AND unit_type   = 'page'
       AND deleted_at IS NULL;

    IF v_total = 0 OR (v_done + v_failed) < v_total THEN
        RETURN;   -- work still outstanding — leave the document alone
    END IF;

    p_final_status := CASE
        WHEN v_failed = 0 THEN 'ready'
        WHEN v_done   = 0 THEN 'failed'
        ELSE 'partial'
    END;

    UPDATE documents
       SET status = p_final_status
     WHERE document_id = p_document_id
       AND deleted_at IS NULL;
END;
$$;

-- ----------------------------------------------------------------------------
-- MANUAL retry (spec 04 POST /documents/{id}/retry + spec 09 recovery note),
-- OWNER-SCOPED (M1A): the UPDATE joins documents and enforces the ownership
-- pattern — a foreign document's units match NOTHING (0 requeued, card
-- untouched), and an unknown/foreign id is indistinguishable from empty.
--
-- What flips to 'pending':
--   * 'failed' units — with attempts RESET TO 0. WHY: the 3-attempt cap
--     governs AUTOMATIC retries (spec 05 backoff); a human pressing Retry
--     is a deliberate new run, so the unit gets a fresh attempt budget.
--   * 'processing' units with an EXPIRED lease — the designated recovery
--     path for the stuck-processing window (spec 09: a worker crash between
--     fail→pending and the retry publish leaves a pending unit with no
--     queued message; here it is expired processing rows).
-- What does NOT change: 'pending' stays pending (already queued — counting
-- it would double-dispatch), 'done' is NEVER touched (spec FR1: completed
-- pages are never re-run).
-- The document card flips to 'processing' when anything was requeued so the
-- UI shows live progress immediately.
--
-- DROP-first: the M1A addendum changed the SIGNATURE (owner params added).
DROP PROCEDURE IF EXISTS sp_ingestion_retry_document(bigint);

CREATE OR REPLACE PROCEDURE sp_ingestion_retry_document(
    p_document_id bigint,
    p_owner_id    bigint,
    p_is_admin    boolean,
    INOUT p_requeued integer DEFAULT 0
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_version integer;
BEGIN
    SELECT current_version INTO v_version
      FROM documents
     WHERE document_id = p_document_id
       AND deleted_at IS NULL
       AND (p_is_admin OR owner_id = p_owner_id);   -- ownership pattern
    IF v_version IS NULL THEN
        RETURN;   -- unknown, soft-deleted, or FOREIGN document → nothing to retry
    END IF;

    WITH requeued AS (
        UPDATE ingestion_units
           SET status      = 'pending',
               attempts    = CASE WHEN status = 'failed' THEN 0 ELSE attempts END,
               error       = NULL,
               started_at  = NULL,
               finished_at = NULL
         WHERE document_id = p_document_id
           AND version_no  = v_version
           AND unit_type   = 'page'
           AND deleted_at IS NULL
           AND (
             status = 'failed'
             OR (status = 'processing'
                 AND started_at < now() - interval '15 minutes')
                 -- Lease value MUST match sp_ingestion_claim_unit's (drift
                 -- means retry and claim disagree about stuck-ness).
           )
        RETURNING 1
    )
    SELECT count(*) INTO p_requeued FROM requeued;

    IF p_requeued > 0 THEN
        UPDATE documents
           SET status = 'processing'
         WHERE document_id = p_document_id
           AND deleted_at IS NULL;
    END IF;
END;
$$;

-- ----------------------------------------------------------------------------
-- Split-table merge (spec 05 step 5): continuation CONFIRMED by the worker's
-- verdict → move the continuation table's cells into the previous table,
-- soft-delete the empty shell, extend page_end, refresh n_rows, and REBUILD
-- the markdown (the answer context and the UI preview read tables.markdown —
-- a merged table must read as one grid; cell text is pipe-escaped so a '|'
-- inside a value cannot break the grid rendering — same rule as the Python
-- _cells_to_markdown, documented on both sides).
-- One transaction: cell move + shell removal + metadata update are atomic.
-- IDEMPOTENT under lease-steal double-store (review SF3): see the scoped
-- delete at the top — a re-run reproduces the identical result.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_ingestion_merge_tables(
    p_prev_table_id    bigint,
    p_current_table_id bigint
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_cur_page_start integer;
    v_cur_page_end   integer;
    v_shift          integer;   -- first row index the moved cells land on
    v_prev_header    text;
    v_moved_first    text;
    v_header         text;
    v_separator      text;
    v_body           text;
BEGIN
    -- Idempotency (review SF3 — lease-steal double-store): the store step is
    -- idempotent (page replace), so THIS merge may run twice with the same
    -- page's data. Remove the previously-merged continuation cells first,
    -- scoped to the CURRENT table's page span:
    --   * double-store of page N → deletes run 1's moved page-N cells, so
    --     the fresh move reproduces the identical result ("wasted work, zero
    --     corruption" — the lease design's guarantee);
    --   * 3-page chains → page N+1's merge deletes only page-N+1 cells
    --     (none exist yet) and leaves the earlier pages' merged cells intact,
    --     so chaining survives.
    -- (The reviewer's original predicate — page_number > prev.page_start —
    -- would also have deleted EARLIER pages' merged cells and broken chains;
    -- this narrower page-span scope implements the same intent. Flagged to
    -- the lead.)
    SELECT page_start, page_end
      INTO v_cur_page_start, v_cur_page_end
      FROM tables
     WHERE table_id = p_current_table_id AND deleted_at IS NULL;

    DELETE FROM table_cells
     WHERE table_id = p_prev_table_id
       AND page_number BETWEEN COALESCE(v_cur_page_start, -1) AND COALESCE(v_cur_page_end, -1)
       AND deleted_at IS NULL;

    -- Shift EVERY row of the continuation table — row 0 included (review
    -- BLOCKER 1: shifting only row_index > 0 stranded row 0 in the shell and
    -- soft-deleting the shell silently dropped the first data row — an NFR2
    -- violation). Rationale for keeping row 0: has_header_row=False only
    -- means no cell was FLAGGED as a header; row 0 on a continuation page is
    -- ordinarily REAL DATA. The ambiguity resolves toward KEEPING — a
    -- spurious repeated header inside the body is visible and harmless,
    -- while losing a data row is silent.
    SELECT COALESCE(MAX(row_index), -1) + 1 INTO v_shift
      FROM table_cells
     WHERE table_id = p_prev_table_id AND deleted_at IS NULL;

    UPDATE table_cells
       SET row_index = row_index + v_shift
     WHERE table_id = p_current_table_id AND deleted_at IS NULL;

    -- Cheap refinement (review): if the moved first row duplicates the prev
    -- table's header row, drop the duplicate (and compact the rows above it)
    -- — a repeated header inside the body is pure noise.
    SELECT '| ' || string_agg(COALESCE(replace(value_text, '|', '\|'), ''), ' | ' ORDER BY col_index) || ' |'
      INTO v_prev_header
      FROM table_cells
     WHERE table_id = p_prev_table_id AND row_index = 0 AND deleted_at IS NULL;
    SELECT '| ' || string_agg(COALESCE(replace(value_text, '|', '\|'), ''), ' | ' ORDER BY col_index) || ' |'
      INTO v_moved_first
      FROM table_cells
     WHERE table_id = p_current_table_id AND row_index = v_shift AND deleted_at IS NULL;

    UPDATE table_cells
       SET table_id = p_prev_table_id
     WHERE table_id = p_current_table_id AND deleted_at IS NULL;

    IF v_moved_first IS NOT NULL AND v_moved_first = v_prev_header THEN
        DELETE FROM table_cells
         WHERE table_id = p_prev_table_id AND row_index = v_shift AND deleted_at IS NULL;
        UPDATE table_cells
           SET row_index = row_index - 1
         WHERE table_id = p_prev_table_id AND row_index > v_shift AND deleted_at IS NULL;
        RAISE NOTICE 'split-table merge: duplicate header row dropped (table %)', p_prev_table_id;
    END IF;

    -- The header-less shell is soft-deleted — its content moved; soft delete
    -- keeps the rows auditable (NFR2: nothing silently dropped).
    UPDATE tables
       SET deleted_at = now()
     WHERE table_id = p_current_table_id;

    UPDATE tables
       SET page_end = GREATEST(page_end, COALESCE(v_cur_page_end, page_end)),
           n_rows   = (SELECT COALESCE(MAX(row_index), 0) + 1
                         FROM table_cells
                        WHERE table_id = p_prev_table_id AND deleted_at IS NULL)
     WHERE table_id = p_prev_table_id;

    -- Rebuild markdown from the surviving cells (header + separator + body),
    -- pipes escaped so values containing '|' cannot break the grid.
    SELECT '| ' || string_agg(COALESCE(replace(value_text, '|', '\|'), ''), ' | ' ORDER BY col_index) || ' |'
      INTO v_header
      FROM table_cells
     WHERE table_id = p_prev_table_id AND row_index = 0 AND deleted_at IS NULL;
    SELECT '| ' || string_agg('---', ' | ' ORDER BY col_index) || ' |'
      INTO v_separator
      FROM table_cells
     WHERE table_id = p_prev_table_id AND row_index = 0 AND deleted_at IS NULL;
    SELECT string_agg(row_line, chr(10) ORDER BY row_index)
      INTO v_body
      FROM (
        SELECT row_index,
               '| ' || string_agg(COALESCE(replace(value_text, '|', '\|'), ''), ' | ' ORDER BY col_index) || ' |' AS row_line
          FROM table_cells
         WHERE table_id = p_prev_table_id AND row_index > 0 AND deleted_at IS NULL
         GROUP BY row_index
      ) rows_agg;

    UPDATE tables
       SET markdown = concat_ws(chr(10), v_header, v_separator, v_body)
     WHERE table_id = p_prev_table_id;
END;
$$;

-- ----------------------------------------------------------------------------
-- Split-table WARNING path (spec 05: merge fails/ambiguous → keep BOTH
-- tables, mark them 'partial', insert a visible warning — NFR2: never
-- silently drop). One transaction: warning row + both status flips.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_ingestion_split_table_warning(
    p_document_id      bigint,
    p_page_number      integer,
    p_prev_table_id    bigint,
    p_current_table_id bigint,
    p_message          text
)
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO warnings (document_id, page_number, kind, message)
    VALUES (p_document_id, p_page_number, 'split_table', left(p_message, 500));

    UPDATE tables
       SET status  = 'partial',
           warning = left(p_message, 500)
     WHERE table_id IN (p_prev_table_id, p_current_table_id)
       AND deleted_at IS NULL;
END;
$$;
