-- ============================================================================
-- V2 — Authentication tables (spec: 01 FR5, 03 data model)
-- Adds users, refresh_tokens, password_resets — and wires document ownership.
-- ============================================================================

-- users — one row per person; role decides visibility (admin sees all)
CREATE TABLE users (
    user_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email         text NOT NULL,
    password_hash text NOT NULL,                     -- bcrypt — plain passwords never stored
    full_name     text,
    role          text NOT NULL DEFAULT 'member',    -- admin | member
    is_active     boolean NOT NULL DEFAULT true,     -- false ⇒ cannot log in
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    deleted_at    timestamptz
);
-- Email uniqueness applies to ACTIVE users only (soft-deleted emails can be reused).
CREATE UNIQUE INDEX idx_users_email ON users (email) WHERE deleted_at IS NULL;

-- refresh_tokens — the "renewal coupons" (stored HASHED, raw token never kept)
CREATE TABLE refresh_tokens (
    refresh_token_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id          bigint NOT NULL REFERENCES users (user_id),
    token_hash       text NOT NULL,                  -- SHA-256 of the token string
    expires_at       timestamptz NOT NULL,           -- hard expiry (~30 days)
    revoked_at       timestamptz,                    -- set = cancelled (logout/rotation/theft)
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    deleted_at       timestamptz
);
CREATE INDEX idx_refresh_tokens_user ON refresh_tokens (user_id);
CREATE INDEX idx_refresh_tokens_hash ON refresh_tokens (token_hash);

-- password_resets — single-use, short-lived reset tickets
CREATE TABLE password_resets (
    password_reset_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id           bigint NOT NULL REFERENCES users (user_id),
    token_hash        text NOT NULL,                 -- single use, ~30-minute life
    expires_at        timestamptz NOT NULL,
    used_at           timestamptz,                   -- set when consumed
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    deleted_at        timestamptz
);
CREATE INDEX idx_password_resets_hash ON password_resets (token_hash);

-- Ownership FKs — documents.owner_id column exists since V1; users exists now.
ALTER TABLE documents
    ADD CONSTRAINT fk_documents_owner FOREIGN KEY (owner_id) REFERENCES users (user_id);
CREATE INDEX idx_documents_owner ON documents (owner_id);

-- updated_at triggers for the V2 tables
DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['users', 'refresh_tokens', 'password_resets'] LOOP
        EXECUTE format(
            'CREATE TRIGGER trg_%s_updated_at BEFORE UPDATE ON %I
             FOR EACH ROW EXECUTE FUNCTION set_updated_at()', t, t
        );
    END LOOP;
END $$;
