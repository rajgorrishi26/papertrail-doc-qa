"""Shared FastAPI dependencies — the JWT guard (M1A).

get_current_user: the REQUIRED guard — every data route depends on it; it
decodes the Bearer token (HS256, short-lived) and loads the LIVE user row
(deactivated/soft-deleted users fail here, spec 02). get_current_user_optional
exists for routes that stay open (health) or pre-auth (the login screen's
own calls).

Failures raise typed AppErrors → the global handler converts them into 401
envelopes (spec 04: missing/invalid/expired → 401).
"""

from typing import Any

import jwt as pyjwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.db.gateway import aexecute_query
from app.core.errors import AppError

# auto_error=False: a MISSING header returns None instead of a bare 403 —
# we control the envelope shape ourselves.
_bearer = HTTPBearer(auto_error=False)


async def _user_from_token(token: str) -> dict[str, Any]:
    """Decode an access token → the live user row (401 on any failure)."""
    try:
        payload = pyjwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
    except pyjwt.ExpiredSignatureError:
        raise AppError("token_expired", "The access token has expired.", 401) from None
    except pyjwt.InvalidTokenError:
        raise AppError("unauthorized", "Invalid access token.", 401) from None

    rows = await aexecute_query(
        "read", "fn_auth_user_by_id", {"p_user_id": int(payload["sub"])}
    )
    user = rows[0] if rows else None
    if user is None or not user["is_active"]:
        # Deactivated or soft-deleted accounts fail here (spec 02: their
        # refresh dies in the refresh flow too — belt and braces).
        raise AppError("unauthorized", "Account not found or deactivated.", 401)
    return user


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict[str, Any]:
    """REQUIRED guard: data routes depend on this (spec 04: every endpoint
    outside /auth/* needs a valid Bearer token)."""
    if credentials is None:
        raise AppError("unauthorized", "Missing Authorization header.", 401)
    return await _user_from_token(credentials.credentials)


async def get_current_user_optional(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict[str, Any] | None:
    """OPTIONAL variant for routes that stay open (health) — returns None
    instead of raising when the token is missing/invalid."""
    if credentials is None:
        return None
    try:
        return await _user_from_token(credentials.credentials)
    except AppError:
        return None


async def get_current_admin_user(
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """ADMIN guard (M6 eval): same JWT chain, then the role check — a non-admin
    gets a 403 envelope (the eval Run button costs real API requests)."""
    if user["role"] != "admin":
        raise AppError("forbidden", "Admin role required.", 403)
    return user
