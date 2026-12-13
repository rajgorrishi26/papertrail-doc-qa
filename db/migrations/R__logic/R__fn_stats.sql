-- ============================================================================
-- R__fn_stats — repeatable migration: aggregate reads for the M6 screens.
--   fn_query_stats    → GET /api/stats   (one honest aggregate row)
--   fn_eval_runs_list → GET /api/eval/runs (runs table, newest first)
-- All reads are active-only (deleted_at IS NULL — spec 03) and
-- OWNER-SCOPED (M1A): admin sees the GLOBAL ledger (incl. NULL-owned
-- pre-auth rows), regular users see strictly their own — the ownership
-- pattern (see fn_documents_list).
-- DROP-first on both: the M1A addendum changed the SIGNATURES.
-- ============================================================================

DROP FUNCTION IF EXISTS fn_query_stats();

CREATE OR REPLACE FUNCTION fn_query_stats(
    p_owner_id bigint,
    p_is_admin boolean
)
RETURNS TABLE (
    total_queries  bigint,
    refused_count  bigint,
    refusal_rate   real,
    avg_latency_ms real,
    tokens_in_sum  bigint,
    tokens_out_sum bigint,
    route_counts   jsonb,
    daily_counts   jsonb
)
LANGUAGE sql
STABLE
AS $$
    SELECT
        (SELECT count(*) FROM query_logs q
          WHERE q.deleted_at IS NULL
            AND (p_is_admin OR q.owner_id = p_owner_id)),
        (SELECT count(*) FROM query_logs q
          WHERE q.deleted_at IS NULL AND q.refused
            AND (p_is_admin OR q.owner_id = p_owner_id)),
        COALESCE(
            (SELECT count(*) FILTER (WHERE q.refused)::real / NULLIF(count(*), 0)
               FROM query_logs q
              WHERE q.deleted_at IS NULL
                AND (p_is_admin OR q.owner_id = p_owner_id)),
            0),
        COALESCE((SELECT avg(q.latency_ms)::real FROM query_logs q
                   WHERE q.deleted_at IS NULL
                     AND (p_is_admin OR q.owner_id = p_owner_id)), 0),
        COALESCE((SELECT sum(q.tokens_in) FROM query_logs q
                   WHERE q.deleted_at IS NULL
                     AND (p_is_admin OR q.owner_id = p_owner_id)), 0),
        COALESCE((SELECT sum(q.tokens_out) FROM query_logs q
                   WHERE q.deleted_at IS NULL
                     AND (p_is_admin OR q.owner_id = p_owner_id)), 0),
        COALESCE(
            (SELECT jsonb_object_agg(route_counts.route, route_counts.c)
               FROM (SELECT route, count(*) AS c
                       FROM query_logs
                      WHERE deleted_at IS NULL
                        AND (p_is_admin OR owner_id = p_owner_id)
                      GROUP BY route) AS route_counts),
            '{}'::jsonb),
        COALESCE(
            (SELECT jsonb_agg(jsonb_build_object('day', days.day, 'count', days.c) ORDER BY days.day)
               FROM (SELECT created_at::date AS day, count(*) AS c
                       FROM query_logs
                      WHERE deleted_at IS NULL
                        AND created_at >= now() - interval '7 days'
                        AND (p_is_admin OR owner_id = p_owner_id)
                      GROUP BY day) AS days),
            '[]'::jsonb);
$$;

-- Eval runs, newest first (M6 eval screen). Capped at 100 — the table is a
-- trend view, not an archive; the harness inserts fresh rows per run.
-- OWNER-SCOPED: eval_runs rows created pre-M1A have owner_id NULL → visible
-- to the ADMIN only (bootstrap admin sees the seeded history).
DROP FUNCTION IF EXISTS fn_eval_runs_list();

CREATE OR REPLACE FUNCTION fn_eval_runs_list(
    p_owner_id bigint,
    p_is_admin boolean
)
RETURNS TABLE (
    eval_run_id     bigint,
    question        text,
    expected_answer text,
    actual_answer   text,
    route           text,
    tokens_in       integer,
    tokens_out      integer,
    latency_ms      integer,
    match_score     real,
    created_at      timestamptz
)
LANGUAGE sql
STABLE
AS $$
    SELECT e.eval_run_id, e.question, e.expected_answer, e.actual_answer,
           e.route, e.tokens_in, e.tokens_out, e.latency_ms, e.match_score,
           e.created_at
    FROM eval_runs e
    WHERE e.deleted_at IS NULL
      AND (p_is_admin OR e.owner_id = p_owner_id)
    ORDER BY e.created_at DESC
    LIMIT 100;
$$;
