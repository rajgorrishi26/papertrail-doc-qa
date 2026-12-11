"""Celery worker entry point (M0 skeleton).

Ingestion tasks arrive in M1 — for now this file exists so the worker
container starts, connects to Redis as its broker, and proves the setup.

Task discovery: Celery auto-imports everything listed in `include`, and
worker/tasks/ is where per-page jobs will live (spec 05).
"""

from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "papertrail",
    # Redis is the "order rail": upload creates tickets, worker picks them up.
    broker=settings.REDIS_URL,
    # Task results are written to Postgres by the tasks themselves —
    # the DB is the source of truth, not Celery's result backend.
    include=["worker.tasks"],
)

# Conservative defaults; tuning notes live in spec 05 (rate limits / backoff).
celery_app.conf.update(
    task_acks_late=True,        # a crashed worker re-delivers its ticket — checkpointing
    worker_prefetch_multiplier=1,  # take one ticket at a time; fair + resumable
)
