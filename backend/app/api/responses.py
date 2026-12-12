"""Response-envelope builders — the single place that knows the wire format.

Spec 04 "Response envelope": EVERY response (success and error) is
    success → {"status": "success", "code": "<operation>", "data": {...}}
    error   → {"status": "error", "code": "<error-code>", "message": "...",
               "details": {...optional...}}

Routes call ok(...) / error(...) and never hand-build JSONResponse, so the
shape can't drift between endpoints.

The content passes through jsonable_encoder BEFORE json.dumps: rows coming
from Postgres carry datetimes (created_at), which json.dumps cannot encode —
a plain JSONResponse here would 500 (that exact bug shipped in M1 and cost
us a startup crash / 500 hunt). Encoding in ONE place keeps every endpoint
safe by construction.
"""

from typing import Any

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse


def ok(code: str, data: Any, status_code: int = 200) -> JSONResponse:
    """Success envelope: {"status": "success", "code", "data"}."""
    content = jsonable_encoder({"status": "success", "code": code, "data": data})
    return JSONResponse(status_code=status_code, content=content)


def error(
    code: str,
    message: str,
    status_code: int,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    """Error envelope: {"status": "error", "code", "message"} (+ details).

    `details` is omitted entirely when absent — the envelope keeps it optional.
    """
    body: dict[str, Any] = {"status": "error", "code": code, "message": message}
    if details is not None:
        body["details"] = jsonable_encoder(details)
    return JSONResponse(status_code=status_code, content=body)
