-- ============================================================================
-- R__fn_health — repeatable migration: DB functions for the health check
--
-- Flyway re-runs R__ files whenever their checksum changes, so editing a
-- function here replaces its definition on the next startup (spec 03).
-- ============================================================================

-- Proves the database is reachable AND that the execute_query gateway works.
-- The /api/health route calls this through the gateway — real proof, not a
-- hardcoded "ok" (M0 definition of done, spec 09).
CREATE OR REPLACE FUNCTION fn_health_check()
RETURNS TABLE (
    status     text,
    checked_at timestamptz
)
LANGUAGE sql
AS $$
    SELECT 'ok'::text, now()::timestamptz;
$$;
