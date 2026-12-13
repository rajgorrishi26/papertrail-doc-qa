-- ============================================================================
-- R__fn_documents — repeatable migration: read functions for documents
--
-- Shapes match the API contract (docs/spec/04-api-contract.md):
--   fn_documents_list  → GET /documents          (list card fields)
--   fn_document_get    → GET /documents/{id}     (detail: pages, tables,
--                                                  warnings, figures count)
--   fn_file_hash_exists→ duplicate guard (409)   (spec 03 "Rules")
--
-- Active-content rule (spec 03): everything here filters deleted_at IS NULL,
-- and page/child aggregates only count the document's CURRENT version —
-- superseded-version rows are kept solely for citation history.
-- ============================================================================

-- One row per active document, newest first, OWNER-SCOPED (M1A).
--
-- THE OWNERSHIP PATTERN (defined here, used by every scoped read — see
-- also fn_document_get, fn_ingestion_retryable_units, fn_queries_*, fn_stats):
--   (p_is_admin OR d.owner_id = p_owner_id)
-- Admin sees ALL rows (including NULL-owned ones — pre-auth documents have
-- no owner and NO backfill rewrote history; the bootstrap admin sees them).
-- Regular users see strictly their own rows; NULL-owned rows are hidden
-- from them (spec 03 ownership rule).
--
-- DROP-first (standard repeatable-migration pattern): the M1A addendum
-- changed the SIGNATURE (owner params added) — Postgres cannot OR-REPLACE
-- past an argument-list change (it would create an overload instead);
-- callers resolve by name + args at runtime.
DROP FUNCTION IF EXISTS fn_documents_list();

CREATE OR REPLACE FUNCTION fn_documents_list(
    p_owner_id bigint,
    p_is_admin boolean
)
RETURNS TABLE (
    id              bigint,        -- API contract name for documents.document_id
    filename        text,
    source          text,
    status          text,
    pages_done      bigint,
    pages_total     integer,
    pages_failed    bigint,
    warning_count   bigint,
    tokens_used     integer,
    seconds_spent   real,
    current_version integer,       -- library rows show "N pages · vN" (M4 meta column)
    created_at      timestamptz
)
LANGUAGE sql
AS $$
    SELECT
        d.document_id,
        d.filename,
        d.source,
        d.status,
        (SELECT count(*)
           FROM ingestion_units iu
          WHERE iu.document_id = d.document_id
            AND iu.version_no  = d.current_version
            AND iu.unit_type   = 'page'
            AND iu.status      = 'done'
            AND iu.deleted_at IS NULL),
        d.total_pages,
        (SELECT count(*)
           FROM ingestion_units iu
          WHERE iu.document_id = d.document_id
            AND iu.version_no  = d.current_version
            AND iu.unit_type   = 'page'
            AND iu.status      = 'failed'
            AND iu.deleted_at IS NULL),
        (SELECT count(*)
           FROM warnings w
          WHERE w.document_id = d.document_id
            AND w.deleted_at IS NULL),
        d.tokens_used,
        d.seconds_spent,
        d.current_version,
        d.created_at
    FROM documents d
    WHERE d.deleted_at IS NULL
      AND (p_is_admin OR d.owner_id = p_owner_id)   -- ownership pattern (see above)
    ORDER BY d.created_at DESC;
$$;

-- Full detail for one document, OWNER-SCOPED (ownership pattern — see
-- fn_documents_list; admin bypass included). Child collections are
-- aggregated to jsonb so the whole detail arrives in ONE row/round-trip
-- (the gateway maps rows to dicts — a single-row jsonb result keeps the
-- service trivially thin). The `tables` column reads the real tables table:
-- it fills as the worker stores extractions.
--
-- DROP-first: the M1A addendum changed the SIGNATURE (owner params added).
DROP FUNCTION IF EXISTS fn_document_get(p_document_id bigint);

CREATE OR REPLACE FUNCTION fn_document_get(
    p_document_id bigint,
    p_owner_id    bigint,
    p_is_admin    boolean
)
RETURNS TABLE (
    document_id     bigint,
    filename        text,
    source          text,
    status          text,
    total_pages     integer,
    current_version integer,
    tokens_used     integer,
    seconds_spent   real,
    created_at      timestamptz,
    pages           jsonb,        -- [{page_number, status, has_warnings}]
    tables          jsonb,        -- [{table_id, title, status, n_rows, n_cols, markdown}]
    warnings        jsonb,        -- [{kind, page_number, message}]
    figures_count   bigint
)
LANGUAGE sql
AS $$
    SELECT
        d.document_id,
        d.filename,
        d.source,
        d.status,
        d.total_pages,
        d.current_version,
        d.tokens_used,
        d.seconds_spent,
        d.created_at,
        COALESCE(
            (SELECT jsonb_agg(jsonb_build_object(
                        'page_number',  p.page_number,
                        'status',       p.status,
                        'has_warnings', p.has_warnings)
                        ORDER BY p.page_number)
               FROM pages p
              WHERE p.document_id = d.document_id
                AND p.version_no  = d.current_version
                AND p.deleted_at IS NULL),
            '[]'::jsonb),
        COALESCE(
            (SELECT jsonb_agg(jsonb_build_object(
                        'table_id', t.table_id,
                        'title',    t.title,
                        'status',   t.status,
                        'n_rows',   t.n_rows,
                        'n_cols',   t.n_cols,
                        'markdown', t.markdown)
                        ORDER BY t.table_id)
               FROM tables t
              WHERE t.document_id = d.document_id
                AND t.version_no  = d.current_version
                AND t.deleted_at IS NULL),
            '[]'::jsonb),
        COALESCE(
            (SELECT jsonb_agg(jsonb_build_object(
                        'kind',        w.kind,
                        'page_number', w.page_number,
                        'message',     w.message)
                        ORDER BY w.warning_id)
               FROM warnings w
              WHERE w.document_id = d.document_id
                AND w.deleted_at IS NULL),
            '[]'::jsonb),
        (SELECT count(*)
           FROM figures f
          WHERE f.document_id = d.document_id
            AND f.version_no  = d.current_version
            AND f.deleted_at IS NULL)
    FROM documents d
    WHERE d.document_id = p_document_id
      AND d.deleted_at IS NULL
      AND (p_is_admin OR d.owner_id = p_owner_id);   -- ownership pattern; no row → 404
$$;

-- Duplicate guard (spec 03 "Rules" + spec 04 POST /documents) — OWNER-SCOPED
-- (review SF6): a re-upload is only a duplicate for the OWNER — two users
-- may legitimately hold identical bytes, and blocking user B with a 409
-- naming user A's file would be a cross-user DISCLOSURE plus a permanent
-- block. Admin uploads keep the global guard (they manage the whole corpus).
-- We scan document_versions (any stored version of an active document, M2
-- semantics); soft-deleted documents release their hash.
--
-- Always returns exactly ONE row (aggregates never produce zero rows):
--   * "exists" is quoted because EXISTS is a reserved SQL keyword and cannot
--     be an unquoted column name.
--   * The guard guarantees at most one ACTIVE document per owner can hold a
--     given hash; the body still selects one row deterministically (oldest)
--     so the reported id and filename are a coherent pair.
--
-- NOTE: this check is only the FAST PATH in the service. sp_documents_create
-- re-checks the hash inside its own transaction (owner-scoped too), so a
-- race between two identical uploads by the SAME owner still cannot
-- duplicate a document.
--
-- DROP-first: the M1A addendum changed the SIGNATURE (owner params added).
DROP FUNCTION IF EXISTS fn_file_hash_exists(text);

CREATE OR REPLACE FUNCTION fn_file_hash_exists(
    p_hash     text,
    p_owner_id bigint,
    p_is_admin boolean
)
RETURNS TABLE (
    "exists"             boolean,
    existing_document_id bigint,
    existing_filename    text
)
LANGUAGE sql
STABLE
AS $$
    -- Pick ONE matching row (oldest document wins) so the id and filename
    -- always come from the SAME document — independent min()s could in
    -- principle pair values from different rows.
    WITH match AS (
        SELECT d.document_id, d.filename
        FROM document_versions dv
        JOIN documents d ON d.document_id = dv.document_id
        WHERE dv.file_hash = p_hash
          AND d.deleted_at IS NULL
          AND (p_is_admin OR d.owner_id = p_owner_id)   -- ownership pattern
        ORDER BY d.created_at, dv.document_version_id
        LIMIT 1
    )
    SELECT
        count(*) > 0,   -- aggregate → always exactly one row, even with no match
        min(document_id),
        min(filename)
    FROM match;
$$;

-- The current version's PDF location + original filename — serves the
-- Q&A workspace's PDF viewer (GET /documents/{id}/file). M5: the viewer
-- streams the file back over HTTP; the worker reads it from the shared
-- volume instead (two consumers, one storage path).
CREATE OR REPLACE FUNCTION fn_document_file(p_document_id bigint)
RETURNS TABLE (
    storage_path text,
    filename     text
)
LANGUAGE sql
STABLE
AS $$
    SELECT dv.storage_path, d.filename
    FROM documents d
    JOIN document_versions dv
      ON dv.document_id = d.document_id AND dv.version_no = d.current_version
    WHERE d.document_id = p_document_id
      AND d.deleted_at IS NULL;
$$;
