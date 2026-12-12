-- ============================================================================
-- R__fn_chunks_search — repeatable migration: retrieval functions for the
-- text path (spec 06 step 2, text branch).
--
-- Both functions return the SAME shape so the Python RRF merge treats them
-- uniformly: chunk_id, content, kind, bbox, page_number, document_id,
-- doc_filename, rank (1 = best).
--
-- Active-content rule (spec 03): deleted_at IS NULL on both sides and
-- version_no = documents.current_version — superseded versions are kept
-- only for citation history, never retrieved. Owner scoping joins here in
-- M1A (query_logs.owner_id / documents.owner_id filters).
-- ============================================================================

-- Vector search: top-k chunks by cosine distance to the question embedding.
--
-- THE CAST MATTERS (V4): the HNSW index is an EXPRESSION index on
-- (embedding::halfvec(2048)) with halfvec_cosine_ops — pgvector caps plain
-- vector HNSW at 2000 dims, so the 2048-dim column is only indexable as
-- halfvec. The ORDER BY below repeats the index expression EXACTLY on the
-- left side and casts the query text → vector(2048) → halfvec(2048) on the
-- right; any deviation (e.g. comparing raw vectors) silently degrades to a
-- sequential scan. (EXPLAIN verified in-container by the lead/tester.)
--
-- p_query_embedding arrives as TEXT (pgvector's own literal form,
-- "[0.1,0.2,...]") because the gateway ships params as JSON/text — the
-- explicit ::vector(2048) parse is part of the index-matching expression.
CREATE OR REPLACE FUNCTION fn_chunks_vector_search(
    p_query_embedding text,
    p_limit           integer
)
RETURNS TABLE (
    chunk_id    bigint,
    content     text,
    kind        text,
    bbox        jsonb,
    page_number integer,
    document_id bigint,
    doc_filename text,
    rank        bigint
)
LANGUAGE sql
STABLE
AS $$
    SELECT
        c.chunk_id,
        c.content,
        c.kind,
        c.bbox,
        c.page_number,
        d.document_id,
        d.filename AS doc_filename,
        row_number() OVER (
            ORDER BY (c.embedding::halfvec(2048))
                 <=> ((p_query_embedding::text)::vector(2048))::halfvec(2048),
                     c.chunk_id        -- deterministic tiebreak (R6): equal
        ) AS rank                      -- distances must not flip between queries
    FROM chunks c
    JOIN documents d ON d.document_id = c.document_id
    WHERE c.deleted_at IS NULL
      AND d.deleted_at IS NULL
      AND c.version_no = d.current_version
      AND c.embedding IS NOT NULL          -- unembedded chunks are invisible (spec 06)
    ORDER BY (c.embedding::halfvec(2048))
         <=> ((p_query_embedding::text)::vector(2048))::halfvec(2048),
             c.chunk_id
    LIMIT p_limit;
$$;

-- Keyword search: top-k chunks by ts_rank against the question.
-- websearch_to_tsquery parses human queries ("revenue AND risks") with the
-- websearch syntax — matches how the UI question box behaves.
CREATE OR REPLACE FUNCTION fn_chunks_keyword_search(
    p_query text,
    p_limit integer
)
RETURNS TABLE (
    chunk_id    bigint,
    content     text,
    kind        text,
    bbox        jsonb,
    page_number integer,
    document_id bigint,
    doc_filename text,
    rank        bigint
)
LANGUAGE sql
STABLE
AS $$
    SELECT
        c.chunk_id,
        c.content,
        c.kind,
        c.bbox,
        c.page_number,
        d.document_id,
        d.filename AS doc_filename,
        row_number() OVER (
            ORDER BY ts_rank(c.tsv, websearch_to_tsquery('english', p_query)) DESC,
                     c.chunk_id        -- deterministic tiebreak (R6), same
        ) AS rank                      -- rationale as the vector function
    FROM chunks c
    JOIN documents d ON d.document_id = c.document_id
    WHERE c.deleted_at IS NULL
      AND d.deleted_at IS NULL
      AND c.version_no = d.current_version
      AND c.tsv @@ websearch_to_tsquery('english', p_query)
    ORDER BY ts_rank(c.tsv, websearch_to_tsquery('english', p_query)) DESC,
             c.chunk_id
    LIMIT p_limit;
$$;
