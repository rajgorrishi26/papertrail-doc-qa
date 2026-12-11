"""Database connection pool.

ONE pool for the whole application, created once at startup (see main.py's
lifespan). The gateway borrows a connection per query — no code anywhere
opens a raw connection itself.
"""

from psycopg_pool import ConnectionPool

from app.core.config import settings

# Module-level singleton; initialized by init_pool() at app startup.
pool: ConnectionPool | None = None


def init_pool() -> None:
    """Create the global pool. Called once at application startup."""
    global pool
    pool = ConnectionPool(
        conninfo=settings.DATABASE_URL,
        min_size=1,      # keep one connection warm
        max_size=10,     # plenty for our scale (spec: 5-15 documents)
        name="papertrail-pool",
        open=True,       # block until at least one connection is ready
    )


def get_pool() -> ConnectionPool:
    """Return the live pool.

    Always call this at USE time (never import the `pool` variable directly —
    importing the name captures its value at import time, which is None
    before startup; that exact bug caused the first 500 on /api/health).
    """
    if pool is None:
        raise RuntimeError("DB pool not initialized — init_pool() runs at app startup")
    return pool


def close_pool() -> None:
    """Close every connection. Called once at application shutdown."""
    global pool
    if pool is not None:
        pool.close()
        pool = None
