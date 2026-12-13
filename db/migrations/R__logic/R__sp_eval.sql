-- ============================================================================
-- R__sp_eval — repeatable migration: writes for eval_runs (M6/M7).
--   sp_eval_runs_import → the eval runner / admin Run button persist scored
--   results so the Eval screen shows the trend (spec 09 M7).
-- ============================================================================

-- Import scored rows (jsonb array, the eval runner's shape) — one
-- transaction: a partially imported run would corrupt the trend view.
-- owner_id: the importing user (the admin Run button / the runner's admin
-- login) — ownership-scoped listing just works (M1A pattern).
CREATE OR REPLACE PROCEDURE sp_eval_runs_import(
    p_owner_id bigint,
    p_rows     jsonb    -- [{"question","expected_answer","actual_answer","route","tokens_in","tokens_out","latency_ms","match_score"}]
)
LANGUAGE plpgsql
AS $$
DECLARE
    item jsonb;
BEGIN
    FOR item IN SELECT * FROM jsonb_array_elements(jsonb_strip_nulls(p_rows::jsonb))
    LOOP
        INSERT INTO eval_runs (owner_id, question, expected_answer, actual_answer,
                               route, tokens_in, tokens_out, latency_ms, match_score)
        VALUES (p_owner_id,
                item->>'question',
                item->>'expected_answer',
                item->>'actual_answer',            -- NULL-safe: absent → SQL NULL
                item->>'route',
                (item->>'tokens_in')::int,
                (item->>'tokens_out')::int,
                (item->>'latency_ms')::int,
                (item->>'match_score')::real);
    END LOOP;
END;
$$;
