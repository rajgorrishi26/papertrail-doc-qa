-- ============================================================================
-- V1 — Core content tables (spec: docs/spec/03-data-model.md)
--
-- Conventions (mandatory, from the spec):
--   * PK = <table>_id, bigint identity — never a bare "id"
--   * FK = same name as the referenced PK, also bigint
--   * every table carries created_at / updated_at / deleted_at (soft delete)
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS vector;

-- ----------------------------------------------------------------------------
-- Helper: keep updated_at fresh on every modification (attached per table below)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ----------------------------------------------------------------------------
-- documents — the anchor: one row per uploaded PDF
-- ----------------------------------------------------------------------------
CREATE TABLE documents (
    document_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id         bigint,                          -- FK → users added in V2
    filename         text NOT NULL,
    storage_path     text NOT NULL,                   -- where the current PDF lives on disk
    file_hash        text NOT NULL,                   -- SHA-256 of current version's bytes
    source           text NOT NULL DEFAULT 'other',   -- edgar | pubtabnet | docvqa | other
    status           text NOT NULL DEFAULT 'queued',  -- queued | processing | ready | partial | failed
    total_pages      integer,
    current_version  integer NOT NULL DEFAULT 1,
    tokens_used      integer NOT NULL DEFAULT 0,
    seconds_spent    real NOT NULL DEFAULT 0,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    deleted_at       timestamptz
);

-- ----------------------------------------------------------------------------
-- document_versions — one row per file-version of a document (update flow)
-- ----------------------------------------------------------------------------
CREATE TABLE document_versions (
    document_version_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id         bigint NOT NULL REFERENCES documents (document_id),
    version_no          integer NOT NULL,
    storage_path        text NOT NULL,               -- kept so historical citations still open
    file_hash           text NOT NULL,
    page_count          integer,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    deleted_at          timestamptz,
    UNIQUE (document_id, version_no)
);
CREATE INDEX idx_document_versions_file_hash ON document_versions (file_hash);

-- ----------------------------------------------------------------------------
-- pages — one row per page of one version; the checkpoint ledger (per-page state)
-- ----------------------------------------------------------------------------
CREATE TABLE pages (
    page_id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id    bigint NOT NULL REFERENCES documents (document_id),
    version_no     integer NOT NULL,
    page_hash      text,                             -- drives update diffing (M2)
    page_number    integer NOT NULL,
    is_scanned     boolean NOT NULL DEFAULT false,
    ocr_confidence real,
    status         text NOT NULL DEFAULT 'pending',  -- pending | processing | done | failed | removed
    has_warnings   boolean NOT NULL DEFAULT false,
    last_error     text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    deleted_at     timestamptz,
    UNIQUE (document_id, version_no, page_number)
);

-- ----------------------------------------------------------------------------
-- chunks — the semantic view: prose pieces with meaning-numbers (embeddings)
-- ----------------------------------------------------------------------------
CREATE TABLE chunks (
    chunk_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id  bigint NOT NULL REFERENCES documents (document_id),
    version_no   integer NOT NULL,
    page_number  integer NOT NULL,
    kind         text NOT NULL DEFAULT 'prose',      -- prose | caption | table_summary
    content      text NOT NULL,
    embedding    vector(${EMBED_DIM}),               -- sized by the chosen embedding model
    bbox         jsonb,                              -- {x, y, w, h} — powers the highlight feature
    confidence   real NOT NULL DEFAULT 1.0,
    tsv          tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    deleted_at   timestamptz
);
-- HNSW works on empty tables (IVFFlat needs rows first) — chosen in M0 decision #2.
CREATE INDEX idx_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX idx_chunks_tsv ON chunks USING gin (tsv);
CREATE INDEX idx_chunks_doc ON chunks (document_id, version_no, page_number);

-- ----------------------------------------------------------------------------
-- tables — the structured view: one row per extracted grid (the "photo frame")
-- ----------------------------------------------------------------------------
CREATE TABLE tables (
    table_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id  bigint NOT NULL REFERENCES documents (document_id),
    version_no   integer NOT NULL,
    title        text,                               -- caption / nearby heading, if found
    page_start   integer,
    page_end     integer,                            -- > page_start ⇒ cross-page table
    n_rows       integer,
    n_cols       integer,
    markdown     text,                               -- readable rendering (UI + answer context)
    status       text NOT NULL DEFAULT 'parsed',     -- parsed | partial | failed
    confidence   real NOT NULL DEFAULT 1.0,
    warning      text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    deleted_at   timestamptz
);

-- ----------------------------------------------------------------------------
-- table_cells — every box of every grid, each cell carrying its column label
-- ----------------------------------------------------------------------------
CREATE TABLE table_cells (
    table_cell_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    table_id      bigint NOT NULL REFERENCES tables (table_id),
    row_index     integer NOT NULL,                  -- 0 = header row
    col_index     integer NOT NULL,
    column_name   text,                              -- header label copied onto every cell
    value_text    text,                              -- exact content as written in the PDF
    value_numeric numeric,                           -- parsed number; NULL when not numeric
    page_number   integer NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    deleted_at    timestamptz
);
CREATE INDEX idx_table_cells_position ON table_cells (table_id, row_index, col_index);
CREATE INDEX idx_table_cells_column ON table_cells (column_name);

-- ----------------------------------------------------------------------------
-- figures — extracted images/charts, pinned to page + position
-- ----------------------------------------------------------------------------
CREATE TABLE figures (
    figure_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id  bigint NOT NULL REFERENCES documents (document_id),
    version_no   integer NOT NULL,
    page_number  integer NOT NULL,
    bbox         jsonb,
    file_path    text NOT NULL,
    caption      text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    deleted_at   timestamptz
);

-- ----------------------------------------------------------------------------
-- warnings — the honesty ledger (no silent data loss, spec NFR2)
-- ----------------------------------------------------------------------------
CREATE TABLE warnings (
    warning_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id bigint NOT NULL REFERENCES documents (document_id),
    page_number integer,
    kind        text NOT NULL,   -- split_table | low_confidence_ocr | unparseable_section
                                 -- | figure_without_caption | other
    message     text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    deleted_at  timestamptz
);
CREATE INDEX idx_warnings_document ON warnings (document_id);

-- ----------------------------------------------------------------------------
-- ingestion_units — the checkpoint to-do list: one ticket per page (per version)
-- ----------------------------------------------------------------------------
CREATE TABLE ingestion_units (
    ingestion_unit_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id       bigint NOT NULL REFERENCES documents (document_id),
    version_no        integer NOT NULL,
    unit_type         text NOT NULL DEFAULT 'page',
    unit_key          integer NOT NULL,              -- the page number this ticket covers
    status            text NOT NULL DEFAULT 'pending', -- pending | processing | done | failed
    attempts          integer NOT NULL DEFAULT 0,    -- max 3 (spec 05: retry/backoff)
    error             text,
    started_at        timestamptz,
    finished_at       timestamptz,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    deleted_at        timestamptz,
    UNIQUE (document_id, version_no, unit_type, unit_key)
);

-- ----------------------------------------------------------------------------
-- vw_qa_cells — the restricted read-only view for the SQL answer path (spec 06)
-- Only ACTIVE content is visible: not soft-deleted, current version only.
-- ----------------------------------------------------------------------------
CREATE VIEW vw_qa_cells AS
SELECT
    tc.table_cell_id,
    t.table_id,
    t.title            AS table_title,
    t.document_id,
    d.filename         AS doc_filename,
    tc.page_number,
    tc.row_index,
    tc.col_index,
    tc.column_name,
    tc.value_text,
    tc.value_numeric
FROM table_cells tc
JOIN tables   t ON t.table_id    = tc.table_id
JOIN documents d ON d.document_id = t.document_id
WHERE tc.deleted_at IS NULL
  AND t.deleted_at  IS NULL
  AND d.deleted_at  IS NULL
  AND t.version_no  = d.current_version;   -- retired versions stay invisible

-- ----------------------------------------------------------------------------
-- Attach the updated_at trigger to every V1 table
-- ----------------------------------------------------------------------------
DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'documents', 'document_versions', 'pages', 'chunks', 'tables',
        'table_cells', 'figures', 'warnings', 'ingestion_units'
    ] LOOP
        EXECUTE format(
            'CREATE TRIGGER trg_%s_updated_at BEFORE UPDATE ON %I
             FOR EACH ROW EXECUTE FUNCTION set_updated_at()', t, t
        );
    END LOOP;
END $$;
