-- ============================================================================
-- R__fn_queries — repeatable migration: read functions for query history
-- (spec 04 GET /queries, GET /queries/{id}). OWNER-SCOPED (M1A): both
-- functions take (p_owner_id, p_is_admin) and apply the ownership pattern
-- (see fn_documents_list — admin sees ALL rows incl. NULL-owned pre-auth
-- entries; regular users see strictly their own).
-- ============================================================================

-- Recent queries, newest first (summary shape — the answer text lives in
-- fn_query_get so the list stays light). Active rows only (spec 03).
-- DROP-first: the M1A addendum changed the SIGNATURE (owner params added).
DROP FUNCTION IF EXISTS fn_queries_recent(bigint, integer);

CREATE OR REPLACE FUNCTION fn_queries_recent(
    p_owner_id bigint,
    p_is_admin boolean,
    p_limit    integer,
    p_offset   integer DEFAULT 0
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
      AND (p_is_admin OR q.owner_id = p_owner_id)   -- ownership pattern
    ORDER BY q.created_at DESC
    LIMIT p_limit
    OFFSET p_offset;
$$;

-- One full query entry (question, answer, stats + the citation records so
-- the M3-F3 verified flags flow end-to-end — the SSE event carries them,
-- and history must be able to render the same truth). OWNER-SCOPED
-- (ownership pattern — see fn_queries_recent).
--
-- DROP-first: the signature changed TWICE since creation (citations column,
-- then owner params) — one DROP of the ORIGINAL signature covers both.
DROP FUNCTION IF EXISTS fn_query_get(p_query_log_id bigint);

CREATE OR REPLACE FUNCTION fn_query_get(
    p_query_log_id bigint,
    p_owner_id     bigint,
    p_is_admin     boolean
)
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
    citations    jsonb        -- [{marker, document_id, page_number, table_id, bbox, verified}]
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
      AND q.deleted_at IS NULL
      AND (p_is_admin OR q.owner_id = p_owner_id);   -- ownership pattern
$$;
