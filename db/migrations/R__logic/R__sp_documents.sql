-- ============================================================================
-- R__sp_documents — repeatable migration: write procedures for documents
--
-- Flyway re-runs R__ files whenever their checksum changes, so editing a
-- procedure here replaces its definition on the next startup (spec 03).
-- Naming convention: writes are sp_<domain>_<action> (spec 03).
-- ============================================================================

-- Creates everything one upload needs, in one transaction:
--   1. documents row (status='queued', current_version=1)
--   2. document_versions row (version_no=1 — the file exactly as uploaded;
--      the M2 update flow appends v2, v3… later)
--   3. ingestion_units: one checkpoint ticket per page, all 'pending'
--      (spec 05: the unit of work is ONE page — crash-safe by construction)
--
-- Duplicate-guard closing (TOCTOU): the service checks the hash in its own
-- transaction, so two simultaneous identical uploads could both pass it.
-- Two defenses inside this procedure's transaction:
--   * pg_advisory_xact_lock keyed on the hash serializes concurrent creates
--     of the SAME bytes (released automatically at COMMIT/ROLLBACK; a
--     collision between two different hashes merely serializes briefly).
--   * a re-check in the SAME transaction as the insert sees the winner of
--     any race. On conflict the procedure returns early WITHOUT raising:
--     p_document_id stays NULL and p_existing_document_id/p_existing_filename
--     report the blocking document, which the service maps to the spec-04
--     409 body.
--   * OWNER-SCOPED (review SF6): the re-check matches the CALLER's own
--     documents only — two owners may legitimately hold identical bytes
--     (blocking user B with a 409 naming user A's file would be cross-user
--     disclosure). The advisory lock still serializes the hash globally, so
--     the two owners' uploads can't interleave the same-version inserts.
--
-- INOUT p_document_id: Postgres procedures cannot RETURN a value, so the
-- new id travels back through the INOUT parameter. The caller passes NULL
-- (or omits it — it has a DEFAULT) and receives the generated id back as a
-- one-row result set (psycopg surfaces it via cur.description — see the
-- gateway). The worker / Feature 2 will flip status to 'processing' when
-- the page jobs are actually enqueued, so we intentionally stay 'queued'.
CREATE OR REPLACE PROCEDURE sp_documents_create(
    -- NO default on p_owner_id: Postgres (42P13) requires every parameter
    -- after one with a default to also have defaults, and our INOUT result
    -- params end the list with defaults — so the plain inputs must have
    -- none. The gateway always passes named arguments, so this is safe.
    p_owner_id      bigint,                -- auth arrives in M1A; caller passes NULL until then
    p_filename      text,
    p_storage_path  text,
    p_file_hash     text,
    p_source        text,
    p_total_pages   integer,
    INOUT p_document_id           bigint DEFAULT NULL,
    INOUT p_existing_document_id  bigint DEFAULT NULL,  -- set on duplicate-guard hit
    INOUT p_existing_filename     text  DEFAULT NULL   -- set on duplicate-guard hit
)
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(p_file_hash, 0));

    SELECT d.document_id, d.filename
      INTO p_existing_document_id, p_existing_filename
    FROM document_versions dv
    JOIN documents d ON d.document_id = dv.document_id
    WHERE dv.file_hash = p_file_hash
      AND d.deleted_at IS NULL
      AND d.owner_id = p_owner_id   -- duplicate guard is OWNER-SCOPED (review SF6)
    LIMIT 1;

    IF p_existing_document_id IS NOT NULL THEN
        RETURN;   -- conflict reported via INOUT params; no rows written
    END IF;

    INSERT INTO documents (
        owner_id, filename, storage_path, file_hash, source,
        status, total_pages, current_version
    )
    VALUES (
        p_owner_id, p_filename, p_storage_path, p_file_hash, p_source,
        'queued', p_total_pages, 1
    )
    RETURNING document_id INTO p_document_id;

    INSERT INTO document_versions (document_id, version_no, storage_path, file_hash, page_count)
    VALUES (p_document_id, 1, p_storage_path, p_file_hash, p_total_pages);

    INSERT INTO ingestion_units (document_id, version_no, unit_type, unit_key, status)
    SELECT p_document_id, 1, 'page', gs, 'pending'
    FROM generate_series(1, p_total_pages) AS gs;
END;
$$;
