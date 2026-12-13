"""Stats/eval reads (M6) — the service layer for the stats routes.

WHY it exists despite being pure pass-through: gateway.py's access rule is
"only services + the worker call it" — routes never touch it directly, and
M1A's per-user scoping will land HERE (the fn signatures grow owner params,
the routes stay untouched). Readability over brevity.
"""

from typing import Any

from app.db.gateway import aexecute_query


async def get_query_stats() -> dict[str, Any]:
    """Aggregate query ledger (shape owned by fn_query_stats)."""
    rows = await aexecute_query("read", "fn_query_stats", {})
    return rows[0] if rows else {}


async def list_eval_runs() -> list[dict[str, Any]]:
    """Evaluation runs, newest first (shape owned by fn_eval_runs_list)."""
    return await aexecute_query("read", "fn_eval_runs_list", {})
