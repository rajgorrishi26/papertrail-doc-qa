"""Queries API routes (M3 + M1A) — thin per spec 02, SSE contract per spec 04.

POST /api/queries is SSE: the STREAM is the contract — no response envelope
around it, no response model (a JSON response model would break the
event-stream). All event formatting lives in qa_service so the wire format
has one owner. The GET endpoints use the normal envelope via ok().
M1A: every handler takes the JWT guard and passes the caller to the service
(all scoping lives behind the service boundary).
"""

from typing import Any

from fastapi import APIRouter, Depends, Query as QueryParam
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import get_current_user
from app.api.responses import ok
from app.services import qa_service

router = APIRouter()


class AskRequest(BaseModel):
    """Request body for POST /api/queries (spec 04).

    document_id (OPTIONAL — the "do B" decision): present → retrieval and
    the SQL-generation hint scope to THAT document; absent/null → the whole
    library (the eval runner's default)."""

    question: str = Field(min_length=1)
    document_id: int | None = None


@router.post("/api/queries", response_model=None)
async def ask_question(
    body: AskRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    """Ask a question → SSE stream (meta → evidence → delta* → citations → done).

    The question + evidence + ledger are OWNER-SCOPED (M1A) — the answer is
    assembled from the caller's documents only. document_id narrows the scope
    to one document (the meta event echoes it as `scoped_to`).
    """
    return StreamingResponse(
        qa_service.ask_question(body.question, user, body.document_id),
        media_type="text/event-stream",
    )


@router.get("/api/queries", response_model=None)
async def list_queries(
    limit: int = QueryParam(default=20, ge=1, le=100),
    offset: int = QueryParam(default=0, ge=0),
    user: dict[str, Any] = Depends(get_current_user),
) -> JSONResponse:
    """The caller's recent queries, newest first (envelope-wrapped)."""
    queries = await qa_service.list_queries(user, limit=limit, offset=offset)
    return ok("query_list", queries)


@router.get("/api/queries/{query_log_id}", response_model=None)
async def get_query(
    query_log_id: int,
    user: dict[str, Any] = Depends(get_current_user),
) -> JSONResponse:
    """One full query entry (question, answer, citations) or 404 envelope."""
    query = await qa_service.get_query(user, query_log_id)
    return ok("query_detail", query)
