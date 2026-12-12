"""Documents API routes (M1 feature 1) — thin per spec 02.

Each handler: validate → call documents_service → shape the HTTP response.
No business logic and no DB access live here; even error bodies follow the
contract (spec 04: {"error": {"code", "message"}}), which is why these
handlers return JSONResponse directly instead of raising HTTPException
(HTTPException would wrap everything in {"detail": ...}).

NOTE (learned the hard way): every decorator below pins response_model=None.
The handlers return raw dicts / JSONResponse, and dict-union-Response return
annotations are NOT valid Pydantic response fields — without response_model
=None FastAPI tries to build a response model from the annotation and dies
AT IMPORT TIME. response_model=None also keeps datetime → ISO 8601 encoding
via jsonable_encoder, which a hand-built JSONResponse cannot do.

Verification lesson: `py_compile` only catches SYNTAX errors — decorator and
annotation failures surface at import. Backend self-check that catches them:
    python -c "from app.main import app"   (run inside the backend container)
"""

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import JSONResponse

from app.services import documents_service
from app.services.documents_service import DuplicateDocumentError, InvalidUploadError

router = APIRouter()


@router.post("/api/documents", response_model=None)
async def upload_document(
    file: UploadFile = File(...),
    source: str = Form("other"),
) -> JSONResponse:
    """Upload a PDF → 202 {document_id, status}. Processing is async (worker)."""
    file_bytes = await file.read()
    try:
        result = await documents_service.create_document(
            file_bytes=file_bytes,
            filename=file.filename or "",
            source=source,
        )
    except InvalidUploadError as exc:
        return JSONResponse(
            status_code=400,
            content={"error": {"code": "invalid_file", "message": str(exc)}},
        )
    except DuplicateDocumentError as exc:
        # Body exactly per spec 04: name the existing document so the UI can
        # link to it. Note: spec's Conventions section wins over its example
        # string — ids serialize as JSON integers, not strings.
        return JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": "duplicate_document",
                    "message": f"This file is already in your library as {exc.existing_filename}.",
                    "existing_document_id": exc.existing_document_id,
                }
            },
        )
    return JSONResponse(status_code=202, content=result)


@router.get("/api/documents", response_model=None)
async def list_documents() -> list[dict]:
    """All active documents, newest first (list-card shape from the DB function).

    Returns the raw list — rows carry datetimes (created_at), which only
    FastAPI's jsonable_encoder can serialize (ISO 8601). JSONResponse here
    would 500 on json.dumps.
    """
    return await documents_service.list_documents()


@router.get("/api/documents/{document_id}", response_model=None)
async def get_document(document_id: int) -> dict | JSONResponse:
    """Detail for one document (pages, tables, warnings, stats) or 404.

    Same datetime rule as the list: the success body goes back as a plain
    dict; JSONResponse is reserved for error bodies (no datetimes).
    """
    document = await documents_service.get_document(document_id)
    if document is None:
        return JSONResponse(
            status_code=404,
            content={
                "error": {
                    "code": "document_not_found",
                    "message": f"No document with id {document_id}.",
                }
            },
        )
    return document
