"""Stats + eval-run read routes (M6) — thin per spec 02, envelope per spec 04.

Shapes are owned by the DB functions; the service layer is the gateway
access point (M1A's per-user scoping lands there, routes stay untouched).
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.api.responses import ok
from app.services import stats_service

router = APIRouter()


@router.get("/api/stats", response_model=None)
async def query_stats() -> JSONResponse:
    """Aggregate query ledger (cards, route breakdown, 7-day counts)."""
    stats = await stats_service.get_query_stats()
    return ok("query_stats", stats)


@router.get("/api/eval/runs", response_model=None)
async def eval_runs() -> JSONResponse:
    """Evaluation runs, newest first (M6 eval screen table)."""
    runs = await stats_service.list_eval_runs()
    return ok("eval_runs", runs)
