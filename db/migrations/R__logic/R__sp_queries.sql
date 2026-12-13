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
-- p_route: the route ACTUALLY used — meta carries the planned route, but a
-- table-path fallback (spec 06 edge case) silently changes it; the log must
-- reflect reality, not the plan.
CREATE OR REPLACE PROCEDURE sp_queries_complete(
    p_query_log_id bigint,
    p_answer       text,
    p_refused      boolean,
    p_tokens_in    integer,
    p_tokens_out   integer,
    p_latency_ms   integer,
    p_route        text
)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE query_logs
       SET answer     = p_answer,
           refused    = p_refused,
           tokens_in  = COALESCE(p_tokens_in, 0),
           tokens_out = COALESCE(p_tokens_out, 0),
           latency_ms = COALESCE(p_latency_ms, 0),
           route      = COALESCE(p_route, route)
     WHERE query_log_id = p_query_log_id
       AND deleted_at IS NULL;
END;
$$;

-- Persist the citations parsed from the finished draft (M3-F1 basic
-- verification; M3-F3 adds the full verifier). verified=false rows are
-- KEPT on purpose — the honesty ledger (spec FR3/NFR2): a dropped claim
-- must stay visible in the log, not vanish. bbox arrives as {x,y,w,h} or
-- null; jsonb_strip_nulls turns JSON null into SQL NULL (same rule as
-- sp_ingestion_store_page). table_id is NULL for chunk citations and set
-- for table-route citations (M3-F2). marker: the [n] the model wrote —
-- persisted (V8) because the UI resolves chips by MARKER (occurrence
-- indices misalign on non-contiguous markers); NULL on pre-V8 rows.
CREATE OR REPLACE PROCEDURE sp_queries_store_citations(
    p_query_log_id bigint,
    p_citations    text    -- JSON: [{"marker","claim","document_id","page_number","table_id","bbox","verified"}]
)
LANGUAGE plpgsql
AS $$
DECLARE
    item jsonb;
BEGIN
    FOR item IN SELECT * FROM jsonb_array_elements(jsonb_strip_nulls(p_citations::jsonb))
    LOOP
        INSERT INTO citations (query_log_id, marker, claim, document_id, page_number,
                               table_id, bbox, verified)
        VALUES (p_query_log_id,
                (item->>'marker')::int,
                item->>'claim',
                (item->>'document_id')::bigint,
                (item->>'page_number')::int,
                (item->>'table_id')::bigint,   -- NULL-safe: absent key → SQL NULL
                item->'bbox',
                (item->>'verified')::boolean);
    END LOOP;
END;
$$;
