"""Auth routes (M1A) — thin per spec 02: validate shape → call
auth_service → envelope. The token/cookie handling lives in lib/auth.js on
the frontend; these endpoints only speak the spec-04 payloads.
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.deps import get_current_user
from app.api.responses import ok
from app.services import auth_service
from fastapi import Depends

router = APIRouter()


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=8)   # server re-validates (≥8) with a friendly message
    full_name: str = ""


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str = ""


@router.post("/api/auth/register", response_model=None)
async def register(body: RegisterRequest) -> JSONResponse:
    """Create an account → 201 with the token pair + user (spec 04)."""
    result = await auth_service.register(body.email, body.password, body.full_name)
    return ok("registered", result, status_code=201)


@router.post("/api/auth/login", response_model=None)
async def login(body: LoginRequest) -> JSONResponse:
    """Verify credentials → 200 with the token pair + user."""
    result = await auth_service.login(body.email, body.password)
    return ok("logged_in", result)


@router.post("/api/auth/refresh", response_model=None)
async def refresh(body: RefreshRequest) -> JSONResponse:
    """Rotate the refresh token → new token pair (theft detection inside)."""
    result = await auth_service.refresh(body.refresh_token)
    return ok("refreshed", result)


@router.post("/api/auth/logout", response_model=None)
async def logout(body: LogoutRequest) -> JSONResponse:
    """Revoke the presented refresh token (spec 04)."""
    result = await auth_service.logout(body.refresh_token or None)
    return ok("logged_out", result)


@router.post("/api/auth/logout-all", response_model=None)
async def logout_all(user: dict = Depends(get_current_user)) -> JSONResponse:
    """Revoke EVERY refresh token of the caller (spec 04) — all sessions die."""
    result = await auth_service.logout_all(user)
    return ok("logged_out", result)


@router.get("/api/auth/me", response_model=None)
async def me(user: dict = Depends(get_current_user)) -> JSONResponse:
    """The current user's profile — REQUIRES a valid access token."""
    return ok("me", user)
