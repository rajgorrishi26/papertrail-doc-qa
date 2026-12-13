-- ============================================================================
-- R__fn_auth — repeatable migration: reads/writes for the auth service
-- (M1A). Passwords are bcrypt-hashed in PYTHON (passlib) — SQL only stores
-- and fetches the hash. Refresh tokens are stored as SHA-256 hashes (V2),
-- never in raw form.
-- ============================================================================

-- Email uniqueness among ACTIVE users (the partial index in V2 is the
-- backstop; this read lets the service fail friendly with a 409).
CREATE OR REPLACE FUNCTION fn_auth_email_exists(p_email text)
RETURNS boolean
LANGUAGE sql
STABLE
AS $$
    SELECT EXISTS (SELECT 1 FROM users u WHERE u.email = p_email AND u.deleted_at IS NULL);
$$;

-- The FIRST-USER-ADMIN bootstrap (application rule, documented in
-- auth_service.register): count active users — zero means the registrant
-- is the founding admin. Deleted users don't count (soft delete ≠ history).
CREATE OR REPLACE FUNCTION fn_auth_user_count()
RETURNS integer
LANGUAGE sql
STABLE
AS $$
    SELECT count(*)::integer FROM users WHERE deleted_at IS NULL;
$$;

CREATE OR REPLACE PROCEDURE sp_auth_user_create(
    p_email         text,
    p_password_hash text,
    p_full_name     text,
    p_role          text,
    INOUT p_user_id bigint DEFAULT NULL
)
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO users (email, password_hash, full_name, role)
    VALUES (p_email, p_password_hash, p_full_name, p_role)
    RETURNING user_id INTO p_user_id;
EXCEPTION
    WHEN unique_violation THEN
        -- TOCTOU (review NIT 8): the service's pre-check raced a concurrent
        -- registration with the same email — the partial unique index fired.
        -- Re-raise with the SAME SQLSTATE (23505) so psycopg surfaces a
        -- UniqueViolation the service maps to a friendly 409.
        RAISE EXCEPTION 'duplicate email: %', p_email USING ERRCODE = '23505';
END;
$$;

-- Login lookup: the HASH travels to Python for bcrypt verification (never
-- exposed over HTTP — the service returns only public fields).
CREATE OR REPLACE FUNCTION fn_auth_user_by_email(p_email text)
RETURNS TABLE (
    user_id       bigint,
    email         text,
    password_hash text,
    full_name     text,
    role          text,
    is_active     boolean
)
LANGUAGE sql
STABLE
AS $$
    SELECT u.user_id, u.email, u.password_hash, u.full_name, u.role, u.is_active
    FROM users u
    WHERE u.email = p_email
      AND u.deleted_at IS NULL;
$$;

-- JWT lookup (get_current_user): the token's `sub` is the user_id — the row
-- must still exist and be active (deactivated/soft-deleted → 401 upstream).
CREATE OR REPLACE FUNCTION fn_auth_user_by_id(p_user_id bigint)
RETURNS TABLE (
    user_id   bigint,
    email     text,
    full_name text,
    role      text,
    is_active boolean
)
LANGUAGE sql
STABLE
AS $$
    SELECT u.user_id, u.email, u.full_name, u.role, u.is_active
    FROM users u
    WHERE u.user_id = p_user_id
      AND u.deleted_at IS NULL;
$$;

CREATE OR REPLACE PROCEDURE sp_auth_refresh_create(
    p_user_id      bigint,
    p_token_hash   text,
    p_expires_at   timestamptz,
    INOUT p_refresh_token_id bigint DEFAULT NULL
)
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO refresh_tokens (user_id, token_hash, expires_at)
    VALUES (p_user_id, p_token_hash, p_expires_at)
    RETURNING refresh_token_id INTO p_refresh_token_id;
END;
$$;

-- Rotation/theft lookup: the row + the user's role/activity (the new access
-- JWT needs the role; a deactivated user's refresh dies here too).
CREATE OR REPLACE FUNCTION fn_auth_refresh_get(p_token_hash text)
RETURNS TABLE (
    refresh_token_id bigint,
    user_id          bigint,
    revoked_at       timestamptz,
    expires_at       timestamptz,
    role             text,
    is_active        boolean
)
LANGUAGE sql
STABLE
AS $$
    SELECT r.refresh_token_id, r.user_id, r.revoked_at, r.expires_at,
           u.role, u.is_active
    FROM refresh_tokens r
    JOIN users u ON u.user_id = r.user_id
    WHERE r.token_hash = p_token_hash
      AND r.deleted_at IS NULL;
$$;

-- Revoke ONE token (rotation + logout).
CREATE OR REPLACE PROCEDURE sp_auth_refresh_revoke(p_token_hash text)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE refresh_tokens
       SET revoked_at = now()
     WHERE token_hash = p_token_hash
       AND revoked_at IS NULL
       AND deleted_at IS NULL;
END;
$$;

-- THEFT DETECTION (spec 04): presenting an already-revoked token revokes
-- the user's ENTIRE token family — a replayed token means the family leaked.
CREATE OR REPLACE PROCEDURE sp_auth_refresh_revoke_family(p_user_id bigint)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE refresh_tokens
       SET revoked_at = now()
     WHERE user_id = p_user_id
       AND revoked_at IS NULL
       AND deleted_at IS NULL;
END;
$$;

-- ----------------------------------------------------------------------------
-- CLAIM-FIRST rotation (review SF5 + BLOCKER fix — the reviewer's SQL):
-- TWO rows per rotation, one atomic procedure/transaction.
--   1. the conditional UPDATE revokes the OLD row IN FULL (revoked_at set,
--      hash KEPT as the tombstone) — the race guard stays: two concurrent
--      refreshes, exactly one matches, the loser gets claimed=false → the
--      service's theft path;
--   2. the winner INSERTS the NEW row unrevoked (a live token for the next
--      cycle).
-- WHY the old row keeps its hash: it is the TOMBSTONE the theft detection
-- reads — a replay of the OLD token finds a revoked row → family revoke +
-- 401 (spec 04). My earlier in-place rewrite (hash overwritten on the
-- revoked row) was doubly broken and is VETOED: the "new" row was born
-- revoked (every second silent refresh logged a fake theft event and killed
-- the session), and the erased tombstone disabled replay detection.
-- A crash between the revoke and the insert leaves old revoked + no new →
-- re-login: the documented honest state.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_auth_refresh_claim(
    p_old_token_hash text,
    p_new_token_hash text,
    p_new_expires_at timestamptz,
    INOUT p_claimed  boolean DEFAULT NULL,   -- true = we own the rotation
    INOUT p_user_id  bigint DEFAULT NULL,    -- whose family the token belongs to
    INOUT p_role     text DEFAULT NULL       -- for the fresh access JWT
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_user_id bigint;
BEGIN
    UPDATE refresh_tokens
       SET revoked_at = now()
     WHERE token_hash = p_old_token_hash
       AND revoked_at IS NULL
       AND deleted_at IS NULL
    RETURNING user_id INTO v_user_id;

    p_claimed := FOUND;
    IF p_claimed THEN
        INSERT INTO refresh_tokens (user_id, token_hash, expires_at)
        VALUES (v_user_id, p_new_token_hash, p_new_expires_at);
        SELECT role INTO p_role FROM users WHERE user_id = v_user_id;
    END IF;
END;
$$;
