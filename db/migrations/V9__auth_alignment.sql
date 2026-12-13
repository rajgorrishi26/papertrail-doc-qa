-- ============================================================================
-- V9 — M1A auth alignment (spec: 03 users/ownership, 02 auth architecture).
--
-- users/refresh_tokens/password_resets ALREADY EXIST (V2); this migration
-- aligns them with the M1A decisions and stamps ownership onto eval_runs:
--   * users.role: default + CHECK switch from the spec's interim 'member'
--     to 'admin' | 'user' (the assignment's vocabulary);
--   * eval_runs.owner_id: nullable interim (the V5 precedent — old rows
--     predate auth; no backfill, no magic data rewriting. The bootstrap
--     admin sees NULL-owned rows; regular users see strictly their own).
--
-- THE ADMIN BOOTSTRAP is an APPLICATION rule, not SQL: the FIRST registered
-- user becomes admin (see auth_service.register). No seeded placeholder
-- rows — credentials must come from a real registration, never from a
-- migration file (migrations live in git; secrets must not).
-- ============================================================================

ALTER TABLE users ALTER COLUMN role SET DEFAULT 'user';
ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_role;
ALTER TABLE users ADD CONSTRAINT ck_users_role CHECK (role IN ('admin', 'user'));

ALTER TABLE eval_runs ADD COLUMN IF NOT EXISTS owner_id bigint REFERENCES users (user_id);
CREATE INDEX IF NOT EXISTS idx_eval_runs_owner ON eval_runs (owner_id);
