"""Health route — real proof that DB and Redis are reachable (M0 DoD, spec 09).

The DB check runs fn_health_check() THROUGH THE GATEWAY — so a green response
proves: pool works → gateway works → Postgres function exists (Flyway ran).
The Redis check pings the broker the worker depends on.

Response uses the spec-04 envelope: ok("health_check", {...}) — and it stays
HTTP 200 even when a dependency is down; the envelope's data carries the
state ("overall": "ok" | "degraded"). (503 semantics revisit: later feature.)
"""

import asyncio

from fastapi import APIRouter
from redis import Redis

from app.api.responses import ok
from app.core.config import settings
from app.db.gateway import aexecute_query

router = APIRouter()


@router.get("/api/health", response_model=None)
async def health():
    """Aggregate health report: database + job-queue broker."""
    # 1) Database: call fn_health_check() via the gateway (in a worker thread).
    db_rows = await aexecute_query("read", "fn_health_check", {})
    db_status = db_rows[0]["status"] if db_rows else "no_rows"

    # 2) Redis: a plain PING — the broker the Celery worker connects to.
    def ping_redis() -> bool:
        # An unreachable broker is a health REPORT, not an API error —
        # redis-py raises ConnectionError, so catch it and report
        # "unreachable" instead of crashing into the generic 500 envelope.
        client = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2)
        try:
            return client.ping()
        except Exception:
            return False
        finally:
            client.close()

    redis_ok = await asyncio.to_thread(ping_redis)

    # "overall" condenses the two dependency checks into one word for
    # dashboards; the individual states stay visible next to it.
    overall = "ok" if (db_status == "ok" and redis_ok) else "degraded"

    return ok(
        "health_check",
        {
            "db": db_status,
            "redis": "ok" if redis_ok else "unreachable",
            "overall": overall,
        },
    )
