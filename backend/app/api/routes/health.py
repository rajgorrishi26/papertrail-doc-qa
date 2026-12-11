"""Health route — real proof that DB and Redis are reachable (M0 DoD, spec 09).

The DB check runs fn_health_check() THROUGH THE GATEWAY — so a green response
proves: pool works → gateway works → Postgres function exists (Flyway ran).
The Redis check pings the broker the worker depends on.
"""

import asyncio

from fastapi import APIRouter
from redis import Redis

from app.core.config import settings
from app.db.gateway import aexecute_query

router = APIRouter()


@router.get("/api/health")
async def health():
    """Aggregate health report: database + job-queue broker."""
    # 1) Database: call fn_health_check() via the gateway (in a worker thread).
    db_rows = await aexecute_query("read", "fn_health_check", {})
    db_status = db_rows[0]["status"] if db_rows else "no_rows"

    # 2) Redis: a plain PING — the broker the Celery worker connects to.
    def ping_redis() -> bool:
        client = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2)
        try:
            return client.ping()
        finally:
            client.close()

    redis_ok = await asyncio.to_thread(ping_redis)

    return {
        "status": "ok" if (db_status == "ok" and redis_ok) else "degraded",
        "db": db_status,
        "redis": "ok" if redis_ok else "unreachable",
    }
