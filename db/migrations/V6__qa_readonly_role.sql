-- ============================================================================
-- V6 — Read-only DB role for the text-to-SQL answer path (spec 06 step 2:
-- "Executed with a read-only DB role").
--
-- WHY a ROLE and not regex validation alone: the generated SQL is LLM
-- output — string matching can never enumerate every way to do harm
-- (function-call DML, cross-table reads of users.password_hash /
-- refresh_tokens.token_hash, pg_sleep DoS...). A permission check beats a
-- string check: with this role, ANY read outside vw_qa_cells is denied by
-- the engine, ALL writes have no grants, and future schema additions are
-- leak-safe by default (no grants ⇒ invisible).
--
-- HOW it applies: the app user (the role Flyway runs as — see flyway.conf)
-- receives membership via GRANT ... TO CURRENT_USER, so backend sessions can
-- SET LOCAL ROLE qa_readonly inside a transaction (see gateway
-- execute_raw_select). NOLOGIN keeps the role unusable for direct logins.
-- ============================================================================

-- ============================================================================
-- V6 — qa_readonly role: the read-only execution identity for AI-generated SQL
-- (spec 06 step 2 — role-based enforcement, not string matching).
--
-- CONVENTION (permanent rule): migrations must NEVER add SECURITY DEFINER
-- functions without an explicit privilege review — a SECURITY-DEFINER function
-- callable by PUBLIC would run as its owner and bypass this role entirely.
-- ============================================================================

CREATE ROLE qa_readonly NOLOGIN;

GRANT SELECT ON vw_qa_cells TO qa_readonly;

-- Membership for the app user = permission to SET ROLE to qa_readonly.
GRANT qa_readonly TO CURRENT_USER;
