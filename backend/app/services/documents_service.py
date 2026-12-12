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
from app.db.gateway import aexecute_query

logger = logging.getLogger(__name__)

# A real PDF always starts with these bytes (spec 04: PDF magic-byte check).
PDF_MAGIC = b"%PDF-"

# `source` values allowed by the data model (spec 03: documents.source).
ALLOWED_SOURCES = {"edgar", "pubtabnet", "docvqa", "other"}


class InvalidUploadError(Exception):
    """The uploaded file is not something we can process (→ HTTP 400)."""


class DuplicateDocumentError(Exception):
    """The file's hash already exists in an active document (→ HTTP 409).

    Carries the offending document's identity so the route can build the
    spec-04 409 body ("already in your library as <filename>") without a
    second lookup.
    """

    def __init__(self, existing_document_id: int, existing_filename: str) -> None:
        super().__init__(f"This file is already in your library as {existing_filename}.")
        self.existing_document_id = existing_document_id
        self.existing_filename = existing_filename


def validate_upload(file_bytes: bytes, filename: str) -> None:
    """Reject anything that is not a plausible PDF within the size limit.

    Raises InvalidUploadError with a user-readable message; the route turns
    that into a 400. Checks run before any disk/DB write, so a rejected
    upload leaves zero side effects.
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
) -> dict[str, Any]:
    """Run the full upload pipeline; return the 202 response body.

    The duplicate check runs BEFORE any write (spec 04: "before any
    processing"), and page counting runs before the file is saved so a
    corrupt-but-magic-matching file leaves no orphan file on disk.
    """
    validate_upload(file_bytes, filename)

    chosen_source = source or "other"
    if chosen_source not in ALLOWED_SOURCES:
        raise InvalidUploadError(
            f"source must be one of: {', '.join(sorted(ALLOWED_SOURCES))}."
        )

    file_hash = compute_file_hash(file_bytes)

    hash_rows = await aexecute_query("read", "fn_file_hash_exists", {"p_hash": file_hash})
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

    # owner_id stays NULL until M1A wires authentication; the procedure
    # creates status='queued' + one pending unit per page in one transaction.
    try:
        created = await aexecute_query(
            "write",
            "sp_documents_create",
            {
                "p_owner_id": None,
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

    return {"document_id": outcome["p_document_id"], "status": "queued"}


async def list_documents() -> list[dict[str, Any]]:
    """All active documents, newest first (shape owned by fn_documents_list)."""
    return await aexecute_query("read", "fn_documents_list", {})


async def get_document(document_id: int) -> dict[str, Any] | None:
    """One document's detail (shape owned by fn_document_get); None = not found."""
    rows = await aexecute_query("read", "fn_document_get", {"p_document_id": document_id})
    return rows[0] if rows else None
