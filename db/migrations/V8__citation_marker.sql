-- ============================================================================
-- V8 — citations.marker: the [n] the model WROTE for this citation.
--
-- WHY persisted (review SF1): the UI resolves citation chips by MARKER —
-- occurrence-order indices misalign when markers are non-contiguous (an
-- answer like "[1] [4]" produces records at indices 0-1; chip [4] must find
-- ITS record's verified flag, not index 3's). The marker travels: SSE event
-- → citations row (this column) → GET /queries/{id} history.
--
-- NULLABLE on purpose: rows written before M3-F3 have no marker — history
-- renders those chips in the neutral "unknown" state instead of guessing.
-- ============================================================================

ALTER TABLE citations ADD COLUMN marker integer;
