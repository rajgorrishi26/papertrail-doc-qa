-- ============================================================================
-- R__fn_queries — repeatable migration: read functions for query history
-- (spec 04 GET /queries, GET /queries/{id}).
-- ============================================================================

-- Recent queries, newest first (summary shape — the answer text lives in
-- fn_query_get so the list stays light). Active rows only (spec 03).
CREATE OR REPLACE FUNCTION fn_queries_recent(
    p_limit  integer,
    p_offset integer DEFAULT 0
)
RETURNS TABLE (
    query_log_id bigint,
    question     text,
    route        text,
    refused      boolean,
    tokens_in    integer,
    tokens_out   integer,
    latency_ms   integer,
    created_at   timestamptz
)
LANGUAGE sql
STABLE
AS $$
    SELECT q.query_log_id, q.question, q.route, q.refused,
           q.tokens_in, q.tokens_out, q.latency_ms, q.created_at
    FROM query_logs q
    WHERE q.deleted_at IS NULL
    ORDER BY q.created_at DESC
    LIMIT p_limit
    OFFSET p_offset;
$$;

-- One full query entry (question, answer, stats + the citation records so
-- the M3-F3 verified flags flow end-to-end — the SSE event carries them,
-- and history must be able to render the same truth). Soft-deleted or
-- unknown id → no row → the API answers 404.
--
-- DROP-first (standard repeatable-migration pattern): the M3-F3 addendum
-- changed the return shape (added citations) — Postgres cannot CREATE OR
-- REPLACE a function whose RETURNS TABLE row type changed; the drop-recreate
-- is atomic per-file and callers resolve by name at runtime.
DROP FUNCTION IF EXISTS fn_query_get(p_query_log_id bigint);

CREATE OR REPLACE FUNCTION fn_query_get(p_query_log_id bigint)
RETURNS TABLE (
    query_log_id bigint,
    question     text,
    route        text,
    answer       text,
    refused      boolean,
    tokens_in    integer,
    tokens_out   integer,
    latency_ms   integer,
    created_at   timestamptz,
    citations    jsonb        -- [{document_id, page_number, table_id, bbox, verified}]
)
LANGUAGE sql
STABLE
AS $$
    SELECT q.query_log_id, q.question, q.route, q.answer, q.refused,
           q.tokens_in, q.tokens_out, q.latency_ms, q.created_at,
           COALESCE(
               (SELECT jsonb_agg(jsonb_build_object(
                            'marker',      c.marker,
                            'document_id', c.document_id,
                            'page_number', c.page_number,
                            'table_id',    c.table_id,
                            'bbox',        c.bbox,
                            'verified',    c.verified)
                            ORDER BY c.citation_id)
                  FROM citations c
                 WHERE c.query_log_id = p_query_log_id
                   AND c.deleted_at IS NULL),
               '[]'::jsonb)
    FROM query_logs q
    WHERE q.query_log_id = p_query_log_id
      AND q.deleted_at IS NULL;
$$;
