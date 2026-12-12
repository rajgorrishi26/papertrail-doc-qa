"""Typed API exceptions (unified response envelope — spec 04 "Response envelope").

WHY one base class: every endpoint that needs to fail simply RAISES an
AppError subclass, and the global exception handler in main.py converts it
into the one error envelope — zero per-route body formatting, and new
endpoints get correct error handling for free.

WHY this is prod-ready: clients parse a single shape; unexpected failures
(never AppError) fall through to the generic 500 handler in main.py, which
logs the full traceback but returns only a safe, generic message — internals
never leak into a response.

Convention: `code` is the stable machine-readable string (spec-04 examples:
"invalid_file", "duplicate_document"); `message` is the human-readable text;
`details` carries optional structured extras.
"""

from typing import Any


class AppError(Exception):
    """Base for every expected (handled) API failure."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class InvalidUploadError(AppError):
    """The uploaded file is not something we can process (→ HTTP 400)."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code="invalid_file", message=message, status_code=400, details=details)


class DuplicateDocumentError(AppError):
    """The file's hash already exists in an active document (→ HTTP 409).

    Carries the blocking document's identity so the envelope's `details`
    can point the client at it without a second lookup.
    """

    def __init__(self, existing_document_id: int, existing_filename: str) -> None:
        super().__init__(
            code="duplicate_document",
            message=f"This file is already in your library as {existing_filename}.",
            status_code=409,
            details={
                "existing_document_id": existing_document_id,
                "existing_filename": existing_filename,
            },
        )


class NotFoundError(AppError):
    """The requested resource does not exist (or is soft-deleted) → HTTP 404."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code=code, message=message, status_code=404, details=details)
