"""Queries API routes (M3 Feature 1) — thin per spec 02.

POST /api/queries is SSE: the STREAM is the contract (spec 04) — no response
envelope around it, no response_model (a JSON response model would break the
event-stream). All event formatting lives in qa_service so the wire format
has one owner. The GET endpoints use the normal envelope via ok().
"""

from fastapi import APIRouter, Query as QueryParam
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.api.responses import ok
from app.services import qa_service

router = APIRouter()


class AskRequest(BaseModel):
    """Request body for POST /api/queries (spec 04)."""

    question: str = Field(min_length=1)


@router.post("/api/queries", response_model=None)
async def ask_question(request: AskRequest) -> StreamingResponse:
    """Ask a question → SSE stream (meta → evidence → delta* → citations → done)."""
    return StreamingResponse(
        qa_service.ask_question(request.question),
        media_type="text/event-stream",
    )


@router.get("/api/queries", response_model=None)
async def list_queries(
    limit: int = QueryParam(default=20, ge=1, le=100),
    offset: int = QueryParam(default=0, ge=0),
) -> JSONResponse:
    """Recent queries, newest first (summary shape, envelope-wrapped)."""
    queries = await qa_service.list_queries(limit=limit, offset=offset)
    return ok("query_list", queries)


@router.get("/api/queries/{query_log_id}", response_model=None)
async def get_query(query_log_id: int) -> JSONResponse:
    """One full query entry (question, answer, stats) or 404 envelope."""
    query = await qa_service.get_query(query_log_id)
    return ok("query_detail", query)
