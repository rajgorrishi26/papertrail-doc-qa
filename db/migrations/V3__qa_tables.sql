-- ============================================================================
-- V3 — Q&A + evaluation tables (spec: 03 data model, 06 retrieval, 08 eval plan)
-- ============================================================================

-- query_logs — one row per question ever asked (history + usage metering)
CREATE TABLE query_logs (
    query_log_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id     bigint NOT NULL REFERENCES users (user_id),
    question     text NOT NULL,
    route        text NOT NULL,                      -- table | text | both | refused
    answer       text,                               -- final answer text as shown
    refused      boolean NOT NULL DEFAULT false,
    tokens_in    integer NOT NULL DEFAULT 0,
    tokens_out   integer NOT NULL DEFAULT 0,
    latency_ms   integer NOT NULL DEFAULT 0,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    deleted_at   timestamptz
);
CREATE INDEX idx_query_logs_owner ON query_logs (owner_id, created_at);

-- citations — one row per verified receipt attached to an answer
CREATE TABLE citations (
    citation_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    query_log_id bigint NOT NULL REFERENCES query_logs (query_log_id),
    claim        text NOT NULL,                      -- the sentence/number being supported
    document_id  bigint NOT NULL REFERENCES documents (document_id),
    page_number  integer NOT NULL,
    table_id     bigint REFERENCES tables (table_id),  -- present when citing a grid
    bbox         jsonb,                              -- exact highlight region on the page
    verified     boolean NOT NULL DEFAULT false,     -- post-verification flag (spec 06 step 4)
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    deleted_at   timestamptz
);
CREATE INDEX idx_citations_query ON citations (query_log_id);

-- eval_questions — the exam paper: seeded once the corpus is fixed (spec 08)
CREATE TABLE eval_questions (
    eval_question_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category         text NOT NULL,                  -- numeric_lookup | cross_doc | narrative | trap
    question         text NOT NULL,
    expected_facts   jsonb,                          -- ground truth, read manually from the PDFs
    unanswerable     boolean NOT NULL DEFAULT false, -- true ⇒ correct behavior is a refusal
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    deleted_at       timestamptz
);

-- eval_results — the graded answer sheets, grouped by run
CREATE TABLE eval_results (
    eval_result_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id           bigint NOT NULL,                -- groups one evaluation run
    eval_question_id bigint NOT NULL REFERENCES eval_questions (eval_question_id),
    passed           boolean NOT NULL,
    detail           jsonb,                          -- expected vs actual, citation checks
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    deleted_at       timestamptz
);
CREATE INDEX idx_eval_results_run ON eval_results (run_id);

-- updated_at triggers for the V3 tables
DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['query_logs', 'citations', 'eval_questions', 'eval_results'] LOOP
        EXECUTE format(
            'CREATE TRIGGER trg_%s_updated_at BEFORE UPDATE ON %I
             FOR EACH ROW EXECUTE FUNCTION set_updated_at()', t, t
        );
    END LOOP;
END $$;
