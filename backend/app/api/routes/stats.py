"""Stats + eval-run read routes (M6 + M1A) — thin per spec 02, envelope per
spec 04. Shapes are owned by the DB functions; the service layer is the
gateway access point and carries the M1A ownership parameters (admin sees
the global ledger, users see their own)."""

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.deps import get_current_user
from app.api.responses import ok
from app.services import stats_service

router = APIRouter()


@router.get("/api/stats", response_model=None)
async def query_stats(user: dict[str, Any] = Depends(get_current_user)) -> JSONResponse:
    """Aggregate query ledger — admin: global; user: strictly their own."""
    stats = await stats_service.get_query_stats(user)
    return ok("query_stats", stats)


@router.get("/api/eval/runs", response_model=None)
async def eval_runs(user: dict[str, Any] = Depends(get_current_user)) -> JSONResponse:
    """Evaluation runs — admin: all; user: strictly their own."""
    runs = await stats_service.list_eval_runs(user)
    return ok("eval_runs", runs)
