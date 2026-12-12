-- ============================================================================
-- V4 — Resize embedding column to the Nemotron 3.5 Embed 1B native dimension.
--
-- WHY: chunks.embedding was created via the ${EMBED_DIM} placeholder at first
-- startup (1024). The production embedding model (nemotron-3.5-embed-1b:free)
-- natively returns 2048-dim vectors. The column is empty (Feature 3 has not
-- run yet), so resizing is trivially safe. HNSW index must be dropped and
-- recreated around the ALTER (Postgres forbids altering an indexed column).
--
-- Future note: the model's vectors are truncatable (Matryoshka-style), so a
-- later migration could reduce the dimension without re-embedding if storage
-- ever matters.
-- ============================================================================

DROP INDEX IF EXISTS idx_chunks_embedding;
ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(2048);
CREATE INDEX idx_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);
