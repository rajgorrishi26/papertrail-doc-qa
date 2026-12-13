"""Stats + eval-run routes (M6/M7 + M1A) — thin per spec 02, envelope per
spec 04. Shapes are owned by the DB functions/services; the admin guard
lives in deps (get_current_admin_user) — the Run button costs ~12 real
requests, so only admins may press it."""

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.api.deps import get_current_admin_user, get_current_user
from app.api.responses import ok
from app.services import eval_service, stats_service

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


class ImportRequest(BaseModel):
    """The scored rows array (the offline runner's result shape)."""

    rows: list[dict[str, Any]]


@router.post("/api/eval/runs/import", response_model=None)
async def import_eval_runs(
    body: ImportRequest,
    admin: dict[str, Any] = Depends(get_current_admin_user),
) -> JSONResponse:
    """Persist scored eval rows (the offline runner's upload path) — ADMIN-ONLY."""
    imported = await stats_service.import_eval_runs(admin["user_id"], body.rows)
    return ok("eval_runs_imported", {"imported": imported})


class RunRequest(BaseModel):
    """Optional body for POST /api/eval/run. `only` (TEST AID): a list of
    bank questions to run instead of the full bank — budget-preserving
    re-verification for the lead/tester. The admin button omits it."""

    only: list[str] | None = None


@router.post("/api/eval/run", response_model=None)
async def run_evaluation(
    admin: dict[str, Any] = Depends(get_current_admin_user),
    body: RunRequest | None = None,
) -> JSONResponse:
    """Run the question bank through the REAL ask flow — ADMIN-ONLY and
    SYNCHRONOUS by design (the admin waits; ~one model request per question,
    minutes). The UI warns before calling; the response is the graded summary."""
    only = body.only if body else None
    summary = await eval_service.run_evaluation(admin, only_questions=only)
    return ok("eval_run_complete", summary)
