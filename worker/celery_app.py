"""Celery worker entry point (M0 skeleton, wired for M1 Feature 2).

Ingestion tasks arrive with M1 — this file exists so the worker container
starts, connects to Redis as its broker, and provides the DB pool the tasks
need (the gateway requires it, spec 02).

Task discovery: Celery auto-imports everything listed in `include`; each new
task module is appended there.
"""

import logging

from celery import Celery
from celery.signals import worker_process_init, worker_process_shutdown

from app.core.config import settings

logger = logging.getLogger(__name__)

celery_app = Celery(
    "papertrail",
    # Redis is the "order rail": upload creates tickets, worker picks them up.
    broker=settings.REDIS_URL,
    # Task results are written to Postgres by the tasks themselves —
    # the DB is the source of truth, not Celery's result backend.
    include=[
        "worker.tasks.process_page",
    ],
)

# NO AUTO-RETRY / NO AUTO-RESUME (user decision): rate-limited documents stay
# paused until the user presses Retry — the manual resume is the only path.
celery_app.conf.update(
    task_acks_late=True,        # a crashed worker re-delivers its ticket — checkpointing
    worker_prefetch_multiplier=1,  # take one ticket at a time; fair + resumable
    # WHY 1: OCR conversions spike RAM per child (models + page images); parallel
    # children on a modest machine get OOM-killed (SIGKILL observed live in the
    # first real run). Serial processing trades speed for stability — pages are
    # queued anyway, so throughput loss is minor.
    worker_concurrency=1,
    # Budget circuit breaker auto-resume (M3-F2.6): wake every 15 min and
    # re-dispatch paused documents' pending units (see resume_rate_limited).
    beat_schedule={
        "resume-rate-limited": {
            "task": "worker.tasks.resume_rate_limited.resume_rate_limited",
            "schedule": 900.0,   # seconds — bounds resume latency, can't hammer
        },
    },
)


# --- Database pool lifecycle -------------------------------------------------
# WHY a signal, not import-time init: Celery prefork runs tasks in CHILD
# processes. A pool created at import time lives in the parent and its
# connections get FORKED into every child — shared sockets corrupt silently.
# worker_process_init fires once per child AFTER the fork, so each worker
# process owns a fresh pool of its own.
@worker_process_init.connect
def init_db_pool(**_kwargs) -> None:
    from app.db.pool import init_pool

    init_pool()
    logger.info("Worker DB pool initialized")


@worker_process_shutdown.connect
def close_db_pool(**_kwargs) -> None:
    from app.db.pool import close_pool

    close_pool()
    logger.info("Worker DB pool closed")
