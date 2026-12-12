-- ============================================================================
-- R__sp_queries — repeatable migration: write procedures for query_logs
-- (spec 06 step 5: the log row is written BEFORE the SSE done event).
--
-- Two-phase on purpose: the meta SSE event must carry the real query_log_id
-- BEFORE any answer exists, so sp_queries_log inserts the row up front
-- (question + route, empty answer), and sp_queries_complete fills the
-- outcome (answer, refused, tokens, latency) right before the done event.
-- A crash between the two leaves an honest empty-answer log row instead of
-- a vanished query.
-- ============================================================================

-- Start a query log entry; returns its id for the SSE meta event.
CREATE OR REPLACE PROCEDURE sp_queries_log(
    p_owner_id       bigint,     -- auth arrives in M1A; caller passes NULL until then
    p_question       text,
    p_route          text,       -- 'table' | 'text' | 'both' | 'refused'
    INOUT p_query_log_id bigint DEFAULT NULL
)
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO query_logs (owner_id, question, route, answer, refused)
    VALUES (p_owner_id, p_question, p_route, '', false)
    RETURNING query_log_id INTO p_query_log_id;
END;
$$;

-- Complete a query log entry (called after the draft stream ends, before
-- the SSE done event — spec 06 step 5).
CREATE OR REPLACE PROCEDURE sp_queries_complete(
    p_query_log_id bigint,
    p_answer       text,
    p_refused      boolean,
    p_tokens_in    integer,
    p_tokens_out   integer,
    p_latency_ms   integer
)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE query_logs
       SET answer     = p_answer,
           refused    = p_refused,
           tokens_in  = COALESCE(p_tokens_in, 0),
           tokens_out = COALESCE(p_tokens_out, 0),
           latency_ms = COALESCE(p_latency_ms, 0)
     WHERE query_log_id = p_query_log_id
       AND deleted_at IS NULL;
END;
$$;
