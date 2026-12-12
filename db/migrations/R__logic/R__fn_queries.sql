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

-- One full query entry (question, answer, stats). Soft-deleted or unknown
-- id → no row → the API answers 404.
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
    created_at   timestamptz
)
LANGUAGE sql
STABLE
AS $$
    SELECT q.query_log_id, q.question, q.route, q.answer, q.refused,
           q.tokens_in, q.tokens_out, q.latency_ms, q.created_at
    FROM query_logs q
    WHERE q.query_log_id = p_query_log_id
      AND q.deleted_at IS NULL;
$$;
