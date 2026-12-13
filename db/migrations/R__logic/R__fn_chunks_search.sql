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
-- OWNER-SCOPED (M1A, review BLOCKER 3): spec 06 "Ownership first" — a
-- question must never retrieve another user's chunk CONTENT.
-- OPTIONAL DOCUMENT SCOPE (the "do B" decision): p_document_id NULL = the
-- whole library (backward compatible — the eval runner and library-wide
-- callers pass nothing); a value restricts retrieval to that document.
-- DROP-first: the signature gains the scope parameter.
DROP FUNCTION IF EXISTS fn_chunks_vector_search(bigint, boolean, text, integer);

CREATE OR REPLACE FUNCTION fn_chunks_vector_search(
    p_owner_id        bigint,
    p_is_admin        boolean,
    p_query_embedding text,
    p_limit           integer,
    p_document_id     bigint DEFAULT NULL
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
      AND (p_is_admin OR d.owner_id = p_owner_id)   -- ownership pattern (BLOCKER 3)
      AND (p_document_id IS NULL OR c.document_id = p_document_id)   -- scope (do B)
    ORDER BY (c.embedding::halfvec(2048))
         <=> ((p_query_embedding::text)::vector(2048))::halfvec(2048),
             c.chunk_id
    LIMIT p_limit;
$$;

-- Keyword search, TWO-TIER (retrieval regression fix — tester RT-ROOT):
--   * tier 1 (strict): websearch_to_tsquery ANDs every term — precise when
--     ALL question words exist in the OCR text;
--   * tier 2 (relaxed): ONLY when tier 1 finds nothing, OR-join the
--     significant lexemes and rank by ts_rank plus a small boost per
--     matching term. WHY this exists: runtime questions contain words absent
--     from the OCR'd text ("operating", "document", "say") — one missing
--     term zeroed the ANDed query → 0 rows → empty evidence → refusal.
--     to_tsvector already strips English stopwords and stems the rest, so
--     the OR list is exactly the significant terms; lexemes are quote-wrapped
--     for to_tsquery safety.
-- Same shape/provenance as before; the tier choice is invisible to callers.
-- plpgsql (not LANGUAGE sql) so tier 2 is only evaluated on a tier-1 miss.
-- OWNER-SCOPED in BOTH tiers (review BLOCKER 3): the ownership pattern via
-- the documents join — user A's chunks never reach user B's evidence.
-- OPTIONAL DOCUMENT SCOPE (the "do B" decision): p_document_id NULL = the
-- whole library; a value restricts BOTH tiers to that document.
-- DROP-first: the signature gains the scope parameter.
DROP FUNCTION IF EXISTS fn_chunks_keyword_search(bigint, boolean, text, integer);

CREATE OR REPLACE FUNCTION fn_chunks_keyword_search(
    p_owner_id    bigint,
    p_is_admin    boolean,
    p_query       text,
    p_limit       integer,
    p_document_id bigint DEFAULT NULL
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
LANGUAGE plpgsql
STABLE
AS $$
BEGIN
    -- Tier 1: strict ANDed websearch query.
    RETURN QUERY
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
                         c.chunk_id        -- deterministic tiebreak (R6)
            ) AS rank
        FROM chunks c
        JOIN documents d ON d.document_id = c.document_id
        WHERE c.deleted_at IS NULL
          AND d.deleted_at IS NULL
          AND c.version_no = d.current_version
          AND c.tsv @@ websearch_to_tsquery('english', p_query)
          AND (p_is_admin OR d.owner_id = p_owner_id)   -- ownership pattern
          AND (p_document_id IS NULL OR c.document_id = p_document_id)   -- scope (do B)
        ORDER BY ts_rank(c.tsv, websearch_to_tsquery('english', p_query)) DESC,
                 c.chunk_id
        LIMIT p_limit;

    IF FOUND THEN
        RETURN;   -- tier 1 hit — tier 2 stays unevaluated
    END IF;

    -- Tier 2: relaxed OR-query. Boost = 0.05 per matching lexeme (ts_rank
    -- values are small; questions matching more terms outrank single-word
    -- hits). Tiebreak on chunk_id stays deterministic (R6).
    RETURN QUERY
        WITH terms AS (
            SELECT lexeme FROM unnest(to_tsvector('english', p_query)) AS t(lexeme)
        ),
        tsq AS (
            SELECT to_tsquery('english', string_agg(quote_literal(lexeme), ' | ')) AS q
            FROM terms
        ),
        scored AS (
            SELECT
                c.chunk_id,
                c.content,
                c.kind,
                c.bbox,
                c.page_number,
                d.document_id,
                d.filename AS doc_filename,
                ts_rank(c.tsv, tsq.q)
                    + 0.05 * (SELECT count(*)
                                FROM terms
                               WHERE c.tsv @@ to_tsquery('english', terms.lexeme)) AS match_score
            FROM chunks c
            JOIN documents d ON d.document_id = c.document_id
            CROSS JOIN tsq
            WHERE c.deleted_at IS NULL
              AND d.deleted_at IS NULL
              AND c.version_no = d.current_version
              AND c.tsv @@ tsq.q
              AND (p_is_admin OR d.owner_id = p_owner_id)   -- ownership pattern
              AND (p_document_id IS NULL OR c.document_id = p_document_id)   -- scope (do B)
        )
        SELECT
            s.chunk_id,
            s.content,
            s.kind,
            s.bbox,
            s.page_number,
            s.document_id,
            s.doc_filename,
            row_number() OVER (
                ORDER BY s.match_score DESC, s.chunk_id
            ) AS rank
        FROM scored s
        ORDER BY s.match_score DESC, s.chunk_id
        LIMIT p_limit;
END;
$$;
