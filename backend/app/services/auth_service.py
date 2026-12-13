"""Authentication service (M1A) — register / login / refresh / logout.

Security decisions baked in here:
  * FIRST-USER-ADMIN bootstrap (the assignment's application rule): the
    database starts empty; the FIRST successful registration becomes the
    founding admin — no seeded credentials in git, no migration-file
    secrets. Every later registrant is a plain 'user'.
  * Refresh tokens are RANDOM (secrets.token_urlsafe) and stored ONLY as
    SHA-256 hashes (V2 table) — a leaked database never leaks reusable
    sessions. Rotation on every refresh; reuse of a REVOKED token = theft
    → the whole token family dies (spec 04).
  * Passwords are bcrypt via passlib; plain passwords never touch the DB.
"""

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt as pyjwt
from passlib.context import CryptContext
from psycopg.errors import UniqueViolation

from app.core.config import settings
from app.core.errors import AppError
from app.db.gateway import aexecute_query

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _hash_token(token: str) -> str:
    """Refresh tokens are stored SHA-256-hashed — the raw value only ever
    exists in the HTTP response and the browser's localStorage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    """The user fields that may leave the service (never the hash)."""
    return {
        "user_id": user["user_id"],
        "email": user["email"],
        "full_name": user.get("full_name"),
        "role": user["role"],
    }


async def _issue_tokens(user_id: int, role: str) -> dict[str, str]:
    """Access JWT (short-lived, HS256) + a fresh hashed refresh token row."""
    now = datetime.now(timezone.utc)
    access = pyjwt.encode(
        {
            "sub": str(user_id),
            "role": role,
            "exp": now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES),
        },
        settings.JWT_SECRET,
        algorithm="HS256",
    )
    raw_refresh = secrets.token_urlsafe(32)
    expires = now + timedelta(days=settings.REFRESH_EXPIRE_DAYS)
    await aexecute_query(
        "write",
        "sp_auth_refresh_create",
        {
            "p_user_id": user_id,
            "p_token_hash": _hash_token(raw_refresh),
            "p_expires_at": expires,
        },
    )
    return {"access_token": access, "refresh_token": raw_refresh, "token_type": "bearer"}


async def register(email: str, password: str, full_name: str | None) -> dict[str, Any]:
    """Create an account (validation → first-admin rule → hash → tokens)."""
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise AppError("invalid_email", "Enter a valid email address.", 400)
    if len(password or "") < 8:
        raise AppError("weak_password", "The password must be at least 8 characters.", 400)

    email_rows = await aexecute_query("read", "fn_auth_email_exists", {"p_email": email})
    # The function returns ONE row whose value is the boolean — a `false`
    # row is truthy as a list, so read the VALUE (live miss: register always
    # 409'd on an empty users table).
    if email_rows and email_rows[0]["fn_auth_email_exists"]:
        raise AppError("duplicate_email", "An account with this email already exists.", 409)

    # FIRST-USER-ADMIN bootstrap: an empty user table makes this registrant
    # the founding admin (see V9 comment — no seeded credentials in git).
    count_rows = await aexecute_query("read", "fn_auth_user_count", {})
    role = "admin" if (count_rows and count_rows[0]["fn_auth_user_count"] == 0) else "user"

    try:
        created = await aexecute_query(
            "write",
            "sp_auth_user_create",
            {
                "p_email": email,
                "p_password_hash": _pwd_context.hash(password),
                "p_full_name": (full_name or "").strip() or None,
                "p_role": role,
            },
        )
    except UniqueViolation:
        # TOCTOU (review NIT 8): the pre-check raced a concurrent registration
        # with the same email — the partial unique index fired; the procedure
        # re-raises with the same SQLSTATE, and we surface a friendly 409.
        raise AppError("duplicate_email", "An account with this email already exists.", 409) from None
    user = {
        "user_id": created[0]["p_user_id"],
        "email": email,
        "full_name": (full_name or "").strip() or None,
        "role": role,
    }
    return {"user": _public_user(user), **await _issue_tokens(user["user_id"], role)}


async def login(email: str, password: str) -> dict[str, Any]:
    """Verify credentials → token pair. Uniform failure message for both
    wrong-email and wrong-password (no account enumeration)."""
    email = (email or "").strip().lower()
    rows = await aexecute_query("read", "fn_auth_user_by_email", {"p_email": email})
    user = rows[0] if rows else None
    if user is None or not _pwd_context.verify(password or "", user["password_hash"]):
        raise AppError("invalid_credentials", "Wrong email or password.", 401)
    if not user["is_active"]:
        raise AppError("account_inactive", "This account has been deactivated.", 403)

    return {"user": _public_user(user), **await _issue_tokens(user["user_id"], user["role"])}


async def refresh(raw_token: str) -> dict[str, Any]:
    """Rotate a refresh token (spec 04): claim-first rotation (review SF5).

    WHY claim-first: the naive read-then-two-writes lets TWO concurrent
    refreshes both succeed — two live tokens for one presented token breaks
    rotation's own invariant. The claim is a SINGLE conditional UPDATE
    (WHERE revoked_at IS NULL): the winner RETIRES the old row (tombstone —
    its hash stays, so replaying the OLD token is detected as theft → family
    revoke + 401) and INSERTS a fresh row for the new token; the loser sees
    zero rows → the same theft path. Both statements share one transaction:
    a crash rolls back fully — the old token stays live and the client
    retries. Two round-trips total (pre-check + claim)."""
    if not raw_token:
        raise AppError("unauthorized", "Missing refresh token.", 401)
    old_hash = _hash_token(raw_token)

    # Pre-check (read-only): unknown / revoked / expired / inactive — each
    # with its own honest failure BEFORE anything is rotated. The revoked
    # case is THEFT: a token explicitly revoked (logout/logout-all) being
    # replayed revokes the user's whole family (spec 04).
    rows = await aexecute_query("read", "fn_auth_refresh_get", {"p_token_hash": old_hash})
    row = rows[0] if rows else None
    if row is None:
        raise AppError("unauthorized", "Unknown refresh token.", 401)
    if row["revoked_at"] is not None:
        await aexecute_query("write", "sp_auth_refresh_revoke_family", {"p_user_id": row["user_id"]})
        raise AppError("token_revoked", "Refresh token was revoked — please sign in again.", 401)
    if row["expires_at"] < datetime.now(timezone.utc):
        raise AppError("token_expired", "The refresh token has expired.", 401)
    if not row["is_active"]:
        raise AppError("account_inactive", "This account has been deactivated.", 403)

    # Claim-first rotation (review BLOCKER fix — the reviewer's SQL): the
    # OLD row is revoked IN FULL (hash KEPT as the replay-detection
    # tombstone) and the NEW row is INSERTED unrevoked, atomically. The
    # conditional UPDATE is the race guard: the loser of a concurrent race
    # sees claimed=false → the theft path below — one live token, always.
    new_raw = secrets.token_urlsafe(32)
    claim = await aexecute_query(
        "write",
        "sp_auth_refresh_claim",
        {
            "p_old_token_hash": old_hash,
            "p_new_token_hash": _hash_token(new_raw),
            "p_new_expires_at": datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_EXPIRE_DAYS),
        },
    )
    claim_row = claim[0] if claim else {}
    if not claim_row.get("p_claimed"):
        # Lost the claim (concurrent refresh won / the token was revoked in
        # between) — the family dies; every session of this user terminates.
        await aexecute_query("write", "sp_auth_refresh_revoke_family", {"p_user_id": row["user_id"]})
        raise AppError("token_revoked", "Refresh token was revoked — please sign in again.", 401)

    user_id = claim_row["p_user_id"]
    role = claim_row["p_role"]
    access = pyjwt.encode(
        {
            "sub": str(user_id),
            "role": role,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES),
        },
        settings.JWT_SECRET,
        algorithm="HS256",
    )
    # The claim retired the old row (tombstone) and inserted the new token's
    # row; the new RAW refresh token was generated for the claim call and is
    # returned to the caller here.
    return {
        "access_token": access,
        "refresh_token": new_raw,
        "token_type": "bearer",
        "role": role,
    }


async def logout(raw_token: str | None) -> dict[str, bool]:
    """Revoke the presented refresh token (idempotent — unknown tokens are
    already unusable and stay 'logged out' by definition)."""
    if raw_token:
        await aexecute_query(
            "write", "sp_auth_refresh_revoke", {"p_token_hash": _hash_token(raw_token)}
        )
    return {"logged_out": True}


async def logout_all(user: dict[str, Any]) -> dict[str, bool]:
    """Revoke EVERY refresh token of the caller (spec 04 /auth/logout-all):
    all sessions die server-side; the local session dies in the frontend."""
    await aexecute_query("write", "sp_auth_refresh_revoke_family", {"p_user_id": user["user_id"]})
    return {"logged_out": True}
