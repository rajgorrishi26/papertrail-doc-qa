"""Circuit-breaker auto-resume (M3-F2.6): a periodic wake that re-dispatches
the pending units of PAUSED ('rate_limited') documents when the budget window
may have reset.

WHY a cadence instead of scheduling at the provider's reset timestamp: the
reset header format varies by provider and parsing it is a correctness risk;
a 15-minute wake bounds resume latency with zero cleverness. If the budget is
STILL exhausted, the first embed trips the breaker again and the document
re-pauses — a self-healing loop bounded by this cadence (and every trip is
logged + visible on the card).
"""

import logging

from app.db.gateway import execute_query
from worker.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task
def resume_rate_limited() -> str:
    """Wake: flip each paused document back to 'processing' and re-dispatch
    its pending page jobs (the embed path retries on its own if the budget
    is still exhausted — the breaker re-pauses within one attempt)."""
    units = execute_query("read", "fn_ingestion_rate_limited_units", {})
    if not units:
        return "nothing_paused"

    resumed_docs: set[int] = set()
    for unit in units:
        if unit["document_id"] not in resumed_docs:
            resumed_docs.add(unit["document_id"])
            # Flip BEFORE dispatch: the page jobs' circuit check exits while
            # the status is 'rate_limited', so the card must move first.
            execute_query(
                "write",
                "sp_ingestion_set_document_status",
                {"p_document_id": unit["document_id"], "p_status": "processing"},
            )

    from worker.tasks.process_page import process_page  # light import at use

    for unit in units:
        process_page.delay(unit["document_id"], unit["version_no"], unit["unit_key"])

    logger.info(
        "Rate-limit resume: dispatched %s page job(s) across %s document(s)",
        len(units), len(resumed_docs),
    )
    return f"resumed {len(resumed_docs)} document(s)"
