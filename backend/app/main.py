"""PaperTrail backend entry point (M0 skeleton).

Wires the FastAPI application: settings, DB connection pool, routers.

Architecture rule (spec 02): routes stay thin — they validate input,
call a service, and shape the response. All SQL goes through
app.db.gateway.execute_query(); no business code writes SQL.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import documents, health
from app.core.config import settings
from app.db.pool import close_pool, init_pool


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Startup/shutdown hook: the DB pool lives exactly as long as the app."""
    init_pool()          # open the connection pool once, share it with every request
    yield
    close_pool()         # close it cleanly when the container stops


app = FastAPI(
    title="PaperTrail",
    description="Multi-modal document ETL & citation-verified Q&A (Assignment 3)",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(health.router)
app.include_router(documents.router)

# Future routers (added by their feature commits, per the development workflow):
#   auth (M1A), queries (M3), stats (M6), eval (M6)
