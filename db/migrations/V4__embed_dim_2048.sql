-- ============================================================================
-- V4 — Resize embedding column to the Nemotron 3.5 Embed 1B native dimension.
--
-- WHY 2048: the production embedding model (nemotron-3.5-embed-1b:free)
-- natively returns 2048-dim vectors. Column is empty (Feature 3 pending) —
-- resize is trivially safe.
--
-- WHY the index uses halfvec: pgvector caps plain `vector` HNSW indexes at
-- 2000 dimensions (54000). The documented solution is a half-precision
-- (halfvec) expression index, which supports up to 4000 dims while keeping
-- the full-precision column for storage. IMPORTANT FOR FEATURE 3: similarity
-- queries must cast both sides — ORDER BY embedding::halfvec(2048) <=> <query>
-- (query as halfvec too) — for the index to be used.
--
-- Future note: the model's vectors are truncatable (Matryoshka-style), so a
-- later migration could reduce the dimension without re-embedding if storage
-- ever matters.
-- ============================================================================

DROP INDEX IF EXISTS idx_chunks_embedding;
ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(2048);
CREATE INDEX idx_chunks_embedding ON chunks USING hnsw ((embedding::halfvec(2048)) halfvec_cosine_ops);
