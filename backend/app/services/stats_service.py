"""Stats/eval reads + eval import (M6/M7 + M1A) — the service layer for the
stats routes.

WHY it exists despite being near pass-through: gateway.py's access rule is
"only services + the worker call it" — routes never touch it directly. The
M1A ownership parameters flow through here (admin → global ledger, user →
own rows — the SQL-side pattern is documented in fn_documents_list).
"""

import json
from typing import Any

from app.db.gateway import aexecute_query


def _owner_params(user: dict[str, Any]) -> dict[str, Any]:
    """The M1A ownership parameters (same pattern as the other services)."""
    return {"p_owner_id": user["user_id"], "p_is_admin": user["role"] == "admin"}


async def get_query_stats(user: dict[str, Any]) -> dict[str, Any]:
    """Aggregate query ledger (shape owned by fn_query_stats)."""
    rows = await aexecute_query("read", "fn_query_stats", _owner_params(user))
    return rows[0] if rows else {}


async def list_eval_runs(user: dict[str, Any]) -> list[dict[str, Any]]:
    """Evaluation runs, newest first (shape owned by fn_eval_runs_list)."""
    return await aexecute_query("read", "fn_eval_runs_list", _owner_params(user))


async def import_eval_runs(owner_id: int, rows: list[dict[str, Any]]) -> int:
    """Persist scored eval rows (the offline runner's upload — M7 Part A).
    One batched procedure call; the importing admin owns the rows."""
    await aexecute_query(
        "write",
        "sp_eval_runs_import",
        {"p_owner_id": owner_id, "p_rows": json.dumps(rows)},
    )
    return len(rows)
