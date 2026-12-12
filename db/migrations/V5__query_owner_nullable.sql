-- ============================================================================
-- V5 — Allow anonymous query logs during M1 (pre-auth interim).
--
-- WHY: query_logs.owner_id was specified NOT NULL for the auth era (M1A).
-- M1 runs without auth, so queries have no owner yet. Make the column
-- nullable for now; M1A keeps the column and requires JWT on all routes,
-- so every NEW row will carry a real owner_id. Old anonymous rows simply
-- predate the auth milestone.
-- ============================================================================

ALTER TABLE query_logs ALTER COLUMN owner_id DROP NOT NULL;
