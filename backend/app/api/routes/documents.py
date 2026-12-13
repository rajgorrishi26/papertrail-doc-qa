"""Documents API routes (M1 + M1A ownership) — thin per spec 02, envelope
per spec 04.

Each handler: validate → call documents_service → wrap in the response
envelope. NOTHING else happens here:

  * Error bodies are never built in routes — services raise AppError
    subclasses and main.py's global exception handlers produce the error
    envelope ({"status": "error", ...}). That's why there is no try/except.
  * Success bodies go through responses.ok(...) so the wire format
    ({"status": "success", "code", "data"}) can't drift between endpoints;
    ok() also handles datetime → ISO 8601 encoding safely.
  * response_model=None is pinned on every decorator: these handlers return
    JSONResponse, and letting FastAPI build a response model from dict-style
    annotations fails AT IMPORT TIME (that exact crash shipped once already).
  * M1A: every handler takes the JWT guard (get_current_user) and passes
    the caller to the service — ALL scoping lives behind the service
    boundary (the SQL ownership pattern), the routes never filter manually.

Verification lesson: `py_compile` only catches SYNTAX errors — decorator and
annotation failures surface at import. Backend self-check that catches them:
    python -c "from app.main import app"   (run inside the backend container)
"""

from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from app.api.deps import get_current_user
from app.api.responses import ok
from app.services import documents_service

router = APIRouter()


@router.post("/api/documents", response_model=None)
async def upload_document(
    file: UploadFile = File(...),
    source: str = Form("other"),
    user: dict[str, Any] = Depends(get_current_user),
) -> JSONResponse:
    """Upload a PDF → 202 envelope {document_id, status}. Processing is
    async; the document is OWNED by the authenticated caller (spec 03)."""
    file_bytes = await file.read()
    result = await documents_service.create_document(
        file_bytes=file_bytes,
        filename=file.filename or "",
        source=source,
        owner_id=user["user_id"],
    )
    return ok("document_uploaded", result, status_code=202)


@router.get("/api/documents", response_model=None)
async def list_documents(user: dict[str, Any] = Depends(get_current_user)) -> JSONResponse:
    """The caller's documents (admins see all), newest first."""
    documents = await documents_service.list_documents(user)
    return ok("document_list", documents)


@router.get("/api/documents/{document_id}", response_model=None)
async def get_document(
    document_id: int,
    user: dict[str, Any] = Depends(get_current_user),
) -> JSONResponse:
    """Detail for one document (pages, tables, warnings, stats).

    Unknown/soft-deleted/FOREIGN id → NotFoundError raised by the service →
    404 envelope from the global handler (ownership is invisible = 404).
    """
    document = await documents_service.get_document(user, document_id)
    return ok("document_detail", document)


@router.post("/api/documents/{document_id}/retry", response_model=None)
async def retry_document(
    document_id: int,
    user: dict[str, Any] = Depends(get_current_user),
) -> JSONResponse:
    """Re-enqueue failed/stuck/pending units → 202 {requeued, dispatched}.

    requeued = units the retry procedure flipped (failed/stuck); dispatched =
    jobs actually sent (includes already-pending units, e.g. the pre-worker
    docs 1–3 rescue). Errors are the global handler's job: unknown/foreign
    id → 404; a document with a live processing lease → 409
    (document_processing) — both as envelopes.
    """
    result = await documents_service.retry_document(user, document_id)
    return ok("document_retry", result, status_code=202)


@router.get("/api/documents/{document_id}/file")
async def get_document_file(
    document_id: int,
    user: dict[str, Any] = Depends(get_current_user),
) -> FileResponse:
    """Stream the CURRENT version's PDF (M5: the Q&A workspace's viewer).

    Like SSE, a file stream bypasses the JSON envelope — the body IS the
    PDF bytes. Ownership is enforced in the service (foreign/unknown → 404).
    """
    path, filename = await documents_service.get_document_file(user, document_id)
    return FileResponse(path, media_type="application/pdf", filename=filename)
