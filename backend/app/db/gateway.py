"""The ONE door to the database (spec 02: data access — decided).

Rules baked in here:
  * No Python business code ever hand-writes SQL. Everything goes through
    execute_query(kind, name, params)...
    EXCEPT the M3-F2 text-to-SQL path (spec 06 step 2), which is the ONE
    documented exception: the QUESTION is translated by the LLM into a
    read-only SELECT over the restricted view vw_qa_cells. Those generated
    queries cannot be pre-named fn_/sp_ functions, so they go through
    execute_raw_select(sql) — which VALIDATES the statement again at this
    boundary (defense in depth: the service validates too, but the gateway
    refuses to run anything that isn't a single, bounded, read-only SELECT).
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

from app.core.config import settings
from app.db import pool as pool_module

# Object names may only be lowercase letters, digits, underscores.
_SAFE_NAME = re.compile(r"^[a-z][a-z0-9_]*$")

# Generated-SQL guard (M3-F2): read-only intent, enforced at the gateway too.
_RAW_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|grant|revoke|truncate|create|copy|vacuum)\b",
    re.IGNORECASE,
)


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


def execute_raw_select(sql: str):
    """Run a VALIDATED, LLM-generated read-only SELECT (M3-F2 exception).

    Spec 02's gateway rule bends here — and only here — for the table path:
    the question-to-SQL translation produces a runtime SELECT over the
    restricted view vw_qa_cells, which by nature has no pre-named fn_ function.
    Validation runs AGAIN in this boundary (the service validated too):
      * must start with SELECT (single statement, no ';'),
      * no DML/DDL keywords (NOTE: fires on keywords inside string literals
        too — accepted trade-off, see qa_service; the role below makes the
        worst case merely a false rejection),
      * must carry a LIMIT ≤ 200 (defense in depth ≥ service strictness),
      * executes AS THE qa_readonly ROLE (V6) with a statement timeout:
        spec 06 mandates a read-only DB role, and permission denied beats
        string matching — cross-table reads fail, writes have no grants,
        function-call DML fails on privilege, future tables stay leak-safe
        by default. SET LOCAL is transaction-scoped, so role and timeout
        expire with this statement (the app user holds membership via V6).

    NO bind parameters, by design: the LLM inlines literal values (e.g.
    ILIKE '%Alpha Corp%'), and psycopg3 — with no params argument — sends
    the statement verbatim, so LIKE wildcards are never misread as
    placeholders (the live incident: '%A' was rejected as an invalid '%o'-
    style placeholder, killing the whole table path for LIKE patterns).
    Anything else raises ValueError instead of reaching the database.
    """
    cleaned = sql.strip()
    if not cleaned.upper().startswith("SELECT"):
        raise ValueError("Raw select must start with SELECT.")
    if ";" in cleaned:
        raise ValueError("Raw select must be a single statement — ';' is forbidden.")
    if _RAW_FORBIDDEN.search(cleaned):
        raise ValueError("Raw select contains a forbidden (non-read) keyword.")
    limit = re.search(r"\bLIMIT\s+(\d+)\b", cleaned, re.IGNORECASE)
    if not limit:
        raise ValueError("Raw select must carry a LIMIT (row-bound reads only).")
    if int(limit.group(1)) > 200:
        raise ValueError("Raw select LIMIT must be at most 200.")

    with pool_module.get_pool().connection() as conn:
        with conn.cursor() as cur:
            # SET LOCAL (transaction-scoped) → role and timeout die with this
            # transaction. QA_SQL_TIMEOUT_SECONDS is an int from our own
            # config — safe to interpolate where SET forbids bind parameters.
            cur.execute("SET LOCAL ROLE qa_readonly")
            cur.execute(f"SET LOCAL statement_timeout = '{settings.QA_SQL_TIMEOUT_SECONDS}s'")
            # NOTE: no params argument — see the docstring on LIKE wildcards.
            cur.execute(cleaned)
            columns = [description[0] for description in cur.description]
            return [dict(zip(columns, row)) for row in cur.fetchall()]


async def aexecute_raw_select(sql: str):
    """Async twin of execute_raw_select (same thread-offload rationale)."""
    return await asyncio.to_thread(execute_raw_select, sql)
