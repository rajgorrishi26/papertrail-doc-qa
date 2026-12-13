-- ============================================================================
-- V7 — eval_runs: one row per evaluation-suite answer (M6 eval screen +
-- the pytest harness's persistence). Versioned migration (schema, spec 03).
--
-- Conventions (spec 03): <table>_id bigint identity PK, timestamp trio +
-- soft-delete trio, no bare "id". NO owner_id yet — M1A adds ownership to
-- every new table along with the existing ones (eval runs are per-user once
-- auth lands).
--
-- Why the answers are denormalized here (question/expected/actual/route/
-- tokens/latency): an eval run is a POINT-IN-TIME snapshot — the harness
-- re-asks the suite questions through the ask flow and grades the result;
-- freezing the answer + match score keeps the M6 table reproducible even
-- when the corpus moves on (a later re-run inserts NEW rows, it never
-- rewrites history — spec 09's gate reads the trend).
-- ============================================================================

CREATE TABLE eval_runs (
    eval_run_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    question        text NOT NULL,
    expected_answer text NOT NULL,
    actual_answer   text,
    route           text,
    tokens_in       integer,
    tokens_out      integer,
    latency_ms      integer,
    match_score     real,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    deleted_at      timestamptz
);

-- Same updated_at maintenance as every V1 table (spec 03 mandatory trio).
CREATE TRIGGER trg_eval_runs_updated_at
    BEFORE UPDATE ON eval_runs
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
