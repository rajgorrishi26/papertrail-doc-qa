"""The ONE door to the database (spec 02: data access — decided).

Rules baked in here:
  * No Python business code ever writes SQL. Everything goes through
    execute_query(kind, name, params).
  * kind="read"  → SELECT * FROM fn_name(...)   (Postgres function)
  * kind="write" → CALL sp_name(...)            (Postgres procedure)
  * Only app/services and the worker may call this module.

Function/procedure names come from OUR migrations (R__*.sql), but we still
validate them against a whitelist pattern — defense in depth, so a bad name
fails loudly instead of reaching the database.
"""

import asyncio
import re
from typing import Any

from app.db import pool as pool_module

# Object names may only be lowercase letters, digits, underscores.
_SAFE_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


def _build_call(kind: str, name: str, params: dict[str, Any]) -> str:
    """Build the CALL statement using named-argument notation (order-independent).

    Example: kind="write", name="sp_documents_create",
             params={"owner_id": 1, "filename": "a.pdf"}
         →  "CALL sp_documents_create(owner_id => %(owner_id)s, filename => %(filename)s)"
    """
    if not _SAFE_NAME.match(name):
        raise ValueError(f"Illegal DB object name: {name!r}")

    # Parameter keys are interpolated as SQL identifiers too ("key => %(...)s"),
    # so they get the same whitelist — defense in depth, same reason as above.
    for key in params:
        if not _SAFE_NAME.match(key):
            raise ValueError(f"Illegal DB parameter name: {key!r}")

    if params:
        args = ", ".join(f"{key} => %({key})s" for key in params)
        call = f"{name}({args})"
    else:
        call = f"{name}()"

    if kind == "read":
        return f"SELECT * FROM {call}"
    if kind == "write":
        return f"CALL {call}"
    raise ValueError(f"kind must be 'read' or 'write', got {kind!r}")


def execute_query(kind: str, name: str, params: dict[str, Any] | None = None):
    """Run a DB function (read) or procedure (write). Synchronous on purpose:
    the Celery worker is sync too, so this exact function serves both sides.

    Returns:
        read  → list[dict] — one dict per row (column name → value)
        write → None for a plain procedure; for a procedure with an INOUT
                parameter (e.g. sp_documents_create handing back the new
                document id), Postgres returns the INOUT values as a one-row
                result set — so cur.description IS set, and we fetch it the
                same way as a read. The transaction commits on exit either way.
    """
    params = params or {}
    sql = _build_call(kind, name, params)

    # get_pool() fetches the live singleton at call time (never capture the
    # pool variable at import time — it is None until startup).
    with pool_module.get_pool().connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            if cur.description is None:
                # No result set → a procedure call ("write"); nothing to fetch.
                return None
            columns = [description[0] for description in cur.description]
            return [dict(zip(columns, row)) for row in cur.fetchall()]


async def aexecute_query(kind: str, name: str, params: dict[str, Any] | None = None):
    """Async twin for FastAPI routes: runs the sync gateway in a worker thread.

    Why a thread instead of a native async driver? ONE code path for both
    FastAPI and Celery (worker is sync). Thread-pool overhead is negligible
    at our scale — readability wins (spec: readable first, clever never).
    """
    return await asyncio.to_thread(execute_query, kind, name, params)
