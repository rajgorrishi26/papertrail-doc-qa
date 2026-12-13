"""Document upload/list business logic (M1 feature 1).

This service owns the rules of an upload, in order (spec 05, top of the
stage diagram):
    validate PDF → hash → duplicate check → count pages → save file →
    create documents row + version row + per-page ingestion units
All database work goes through the gateway — no SQL here (spec 02).

Listing/detail is a thin pass-through over fn_documents_list /
fn_document_get; the JSON shapes are defined by those DB functions.
"""

import hashlib
import io
import logging
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from app.core.config import settings
from app.core.errors import AppError, DuplicateDocumentError, InvalidUploadError, NotFoundError
from app.db.gateway import aexecute_query


def _owner_params(user: dict[str, Any]) -> dict[str, Any]:
    """The M1A ownership parameters every scoped read takes: the caller's id
    + their admin flag (see fn_documents_list for the SQL-side pattern)."""
    return {"p_owner_id": user["user_id"], "p_is_admin": user["role"] == "admin"}

logger = logging.getLogger(__name__)

# A real PDF always starts with these bytes (spec 04: PDF magic-byte check).
PDF_MAGIC = b"%PDF-"

# `source` values allowed by the data model (spec 03: documents.source).
ALLOWED_SOURCES = {"edgar", "pubtabnet", "docvqa", "other"}


def validate_upload(file_bytes: bytes, filename: str) -> None:
    """Reject anything that is not a plausible PDF within the size limit.

    Raises InvalidUploadError (an AppError → the global handler turns it
    into the 400 envelope). Checks run before any disk/DB write, so a
    rejected upload leaves zero side effects.
    """
    if not filename:
        raise InvalidUploadError("The uploaded file must have a name.")
    if not file_bytes:
        raise InvalidUploadError("The uploaded file is empty.")
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(file_bytes) > max_bytes:
        raise InvalidUploadError(
            f"The file exceeds the {settings.MAX_UPLOAD_MB} MB upload limit."
        )
    if not file_bytes.startswith(PDF_MAGIC):
        raise InvalidUploadError("Only PDF files are accepted.")


def compute_file_hash(file_bytes: bytes) -> str:
    """SHA-256 of the raw bytes — content-based, so renamed copies collide."""
    return hashlib.sha256(file_bytes).hexdigest()


def count_pages(file_bytes: bytes) -> int:
    """Number of pages, via pypdf (lightweight — Docling stays in the worker).

    A file that passes the magic-byte check can still be structurally broken;
    pypdf is the first real open, so its failure means "not a usable PDF"
    (→ 400) rather than a server error.
    """
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        total_pages = len(reader.pages)
    except Exception as exc:  # pypdf raises various parse errors — all mean "bad pdf"
        raise InvalidUploadError("The PDF could not be opened — it appears to be corrupt.") from exc

    # A PDF with zero pages would create a document with zero ingestion units
    # — nothing would ever process it and it would sit in 'queued' forever.
    # Nothing is silently stuck (spec 00), so it's a 400 instead.
    if total_pages == 0:
        raise InvalidUploadError("The PDF contains no pages.")

    return total_pages


def save_pdf(file_bytes: bytes, file_hash: str) -> str:
    """Write the PDF under storage/{hash-prefix}/v1/original.pdf; return the path.

    Content-addressed folder: the same bytes always land in the same place,
    which makes the duplicate guard and the M2 version flow cheap to reason
    about. The stored path is relative because BOTH backend and worker
    containers mount ./storage at /app/storage — a relative path resolves
    identically in either container. Forward slashes keep the path stable
    across dev (Windows) and containers (Linux).
    """
    directory = Path("storage") / file_hash[:16] / "v1"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "original.pdf"
    target.write_bytes(file_bytes)
    return target.as_posix()


async def create_document(
    file_bytes: bytes,
    filename: str,
    source: str | None,
    owner_id: int,
) -> dict[str, Any]:
    """Run the full upload pipeline; return the 202 response body.

    The duplicate check runs BEFORE any write (spec 04: "before any
    processing"), and page counting runs before the file is saved so a
    corrupt-but-magic-matching file leaves no orphan file on disk.
    The duplicate guard is deliberately GLOBAL (any owner's stored version
    blocks a re-upload — spec 03 "Rules"): identical content is identical
    content, regardless of who uploaded it first.
    """
    validate_upload(file_bytes, filename)

    chosen_source = source or "other"
    if chosen_source not in ALLOWED_SOURCES:
        raise InvalidUploadError(
            f"source must be one of: {', '.join(sorted(ALLOWED_SOURCES))}."
        )

    file_hash = compute_file_hash(file_bytes)

    hash_rows = await aexecute_query(
        "read",
        "fn_file_hash_exists",
        {"p_hash": file_hash, **_owner_params(user)},
    )
    # fn_file_hash_exists always returns exactly one row:
    # ("exists", existing_document_id, existing_filename) — id/name are NULL
    # when no active document holds the hash.
    existing = hash_rows[0] if hash_rows else None
    if existing is not None and existing["exists"]:
        raise DuplicateDocumentError(
            existing_document_id=existing["existing_document_id"],
            existing_filename=existing["existing_filename"],
        )

    total_pages = count_pages(file_bytes)
    storage_path = save_pdf(file_bytes, file_hash)

    # owner_id comes from the JWT (M1A): the document is owned by its
    # uploader; the procedure creates status='queued' + one pending unit per
    # page in one transaction.
    try:
        created = await aexecute_query(
            "write",
            "sp_documents_create",
            {
                "p_owner_id": owner_id,
                "p_filename": filename,
                "p_storage_path": storage_path,
                "p_file_hash": file_hash,
                "p_source": chosen_source,
                "p_total_pages": total_pages,
            },
        )
    except Exception:
        # The DB write failed — remove the just-written PDF so no orphan file
        # accumulates on disk for an upload we rejected (nothing silently
        # left behind; spec 00).
        Path(storage_path).unlink(missing_ok=True)
        logger.warning("Removed orphan PDF after failed DB create: %s", storage_path)
        raise

    outcome = created[0] if created else {}
    if outcome.get("p_document_id") is None:
        # The procedure re-checked the hash inside its own transaction (its
        # advisory lock closes the TOCTOU race our fast-path check can't) and
        # refused. It reports the blocking document through INOUT params.
        raise DuplicateDocumentError(
            existing_document_id=outcome.get("p_existing_document_id"),
            existing_filename=outcome.get("p_existing_filename") or filename,
        )

    document_id = outcome["p_document_id"]

    # Enqueue AFTER the create committed — the page tickets exist only now
    # (spec 05 order: create units → enqueue jobs). One job per page.
    # Function-level import on purpose: the task module pulls in Docling
    # (heavy AI libraries) and we don't want that loaded on every API import
    # — only when an upload actually happens.
    from worker.tasks.process_page import process_page

    for page_number in range(1, total_pages + 1):
        process_page.delay(document_id, 1, page_number)

    # Flip the card immediately so the UI shows live progress (spec FR1);
    # the worker's finalize step moves it to ready/partial/failed later.
    await aexecute_query(
        "write",
        "sp_ingestion_set_document_status",
        {"p_document_id": document_id, "p_status": "processing"},
    )

    return {"document_id": document_id, "status": "processing"}


async def list_documents(user: dict[str, Any]) -> list[dict[str, Any]]:
    """The caller's documents (admins see all), newest first — shape owned
    by fn_documents_list, scoping via the M1A ownership pattern."""
    return await aexecute_query(
        "read", "fn_documents_list", {**_owner_params(user)}
    )


async def get_document(user: dict[str, Any], document_id: int) -> dict[str, Any]:
    """One document's detail (shape owned by fn_document_get), OWNER-SCOPED.

    Raises NotFoundError (→ 404 envelope) when the id is unknown,
    soft-deleted, or OWNED BY SOMEONE ELSE — ownership is invisible = 404
    (spec 03: user B cannot even learn that user A's document exists).
    """
    rows = await aexecute_query(
        "read",
        "fn_document_get",
        {"p_document_id": document_id, **_owner_params(user)},
    )
    if not rows:
        raise NotFoundError(
            "document_not_found",
            f"No document with id {document_id}.",
        )
    return rows[0]


async def retry_document(user: dict[str, Any], document_id: int) -> dict[str, Any]:
    """Manual retry (spec 04 POST /documents/{id}/retry): re-enqueue and
    re-dispatch page jobs for the CURRENT version, OWNER-SCOPED.

    Three rescue classes (spec 09 notes this endpoint as the designated
    recovery path):
      * 'failed' units — the retry procedure resets their attempt budget;
      * 'processing' units with an EXPIRED lease (stuck rows, e.g. the
        fail→retry publish window) — flipped back to 'pending';
      * 'pending' units that were never dispatched (pre-worker-era documents
        stuck in 'queued') — dispatched here, claim absorbs duplicates.
    A LIVE lease (a worker genuinely running a page right now) → 409.
    """
    # 404 for unknown/soft-deleted/FOREIGN documents (also gives us
    # current_version for dispatching).
    document = await get_document(user, document_id)

    units = await aexecute_query(
        "read",
        "fn_ingestion_retryable_units",
        {"p_document_id": document_id, **_owner_params(user)},
    )
    live_processing = [
        unit for unit in units
        if unit["status"] == "processing" and not unit["lease_expired"]
    ]
    if live_processing:
        raise AppError(
            "document_processing",
            "The document is currently processing — retry is unavailable until workers finish or the lease expires.",
            409,
        )

    # Flip failed/stuck units to 'pending' (fresh attempt budget for failed
    # ones) + flip the card to 'processing' when anything was requeued.
    created = await aexecute_query(
        "write",
        "sp_ingestion_retry_document",
        {"p_document_id": document_id, **_owner_params(user)},
    )
    requeued = created[0]["p_requeued"] if created else 0

    # Dispatch AFTER the retry committed. Every retryable unit gets a job —
    # including already-'pending' ones (the docs 1–3 rescue: those units were
    # never dispatched; duplicate deliveries are harmless because the atomic
    # claim accepts a pending unit exactly once).
    # Function-level import: same WHY as create_document (Docling stays off
    # the API import path).
    from worker.tasks.process_page import process_page

    dispatched = 0
    try:
        for unit in units:
            process_page.delay(document_id, document["current_version"], unit["unit_key"])
            dispatched += 1
    except Exception:
        # Broker down → units stay pending + the card is already flipped, but
        # no jobs are queued. Diagnosable, not mysterious: the documented
        # pending-window rule (spec 09) applies — the NEXT retry dispatches.
        logger.exception("Retry dispatch failed for doc=%s — units remain pending", document_id)

    if dispatched > 0:
        # Q1 decision: the card reflects jobs-in-flight IMMEDIATELY — even a
        # pure-pending rescue (requeued=0 but dispatched>0) flips to
        # 'processing' instead of waiting for the first worker claim.
        # (The retry procedure already flipped it when requeued > 0; this is
        # the pending-only rescue's flip.)
        await aexecute_query(
            "write",
            "sp_ingestion_set_document_status",
            {"p_document_id": document_id, "p_status": "processing"},
        )

    # requeued = units the PROCEDURE actually flipped (failed/stuck);
    # dispatched = jobs sent (includes already-pending units). Both are
    # honest separately — requeued never inflates with re-dispatches.
    return {"requeued": requeued, "dispatched": dispatched}


async def get_document_file(user: dict[str, Any], document_id: int) -> tuple[Path, str]:
    """Resolve the CURRENT version's PDF on disk for HTTP streaming (M5:
    the Q&A workspace's viewer). Returns (path, original filename).

    OWNERSHIP first: get_document raises 404 for foreign/unknown documents;
    only then is the file path resolved (fn_document_file). Traversal guard:
    storage paths are written by us as relative `storage/{hash}/v{N}`
    strings — the resolved path must stay inside the storage root or the
    request 404s (never serves an arbitrary file)."""
    await get_document(user, document_id)   # ownership + existence gate
    rows = await aexecute_query(
        "read",
        "fn_document_file",
        {"p_document_id": document_id},
    )
    if not rows:
        raise NotFoundError("document_not_found", "Document not found.")
    storage_path = rows[0]["storage_path"]
    filename = rows[0]["filename"]

    root = Path("storage").resolve()
    resolved = Path(storage_path).resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        raise NotFoundError("document_not_found", "Document file not available.") from None
    if not resolved.is_file():
        raise NotFoundError("document_not_found", "Document file not available on disk.")
    return resolved, filename
