"""OpenRouter embedding client (M1 Feature 3) — the ONLY caller of the
embeddings endpoint.

Job: turn a batch of chunk texts into vectors — batched (one request per
page, spec 05), paced (NFR1: min interval from RATE_LIMIT_RPM), 429-aware
(wait + bounded retry), and validated against the schema's EMBED_DIM
(V4 made chunks.embedding vector(2048); a mismatched vector would be
rejected by Postgres anyway, but we fail fast with the actual-vs-expected
numbers so the misconfiguration is obvious in the logs).

Lives in backend/app/services/ so the worker task and the future Q&A query
path (M3 embeds the QUESTION too) reuse the same client.

WHY OpenRouterError is NOT an AppError: the AppError → envelope machinery
belongs to the API process; the worker has no HTTP surface. Worker failures
are typed locally (code + retryable flag) and routed to the task's retry
classification (_is_retryable) instead.
"""

import logging
import time
from typing import Any

import httpx

from app.core.config import settings
from worker.tasks.quality_gate import classify_rate_limit

logger = logging.getLogger(__name__)

# Bounded retry on rate limiting: 429 → wait → try again, at most 2 retries
# after the initial attempt. Beyond that, the error surfaces as retryable
# and the page-level machinery (backoff 10s/60s/300s) takes over.
MAX_429_RETRIES = 2
RETRY_WAIT_SECONDS = (5, 15)   # wait before 429-retry 1 and 2
REQUEST_TIMEOUT_SECONDS = 30.0

# NFR1 pacing: never send two OpenRouter requests closer together than
# 60 / RATE_LIMIT_RPM seconds. A monotonic timestamp + sleep is deliberately
# simple: calls are minutes apart at our RPM, one worker at a time touches
# this module, and a token bucket would be machinery we can't measure.
_last_request_at: float | None = None


class OpenRouterError(Exception):
    """OpenRouter failure with a stable machine code + retryability hint."""

    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class RateLimitDaily(OpenRouterError):
    """Daily-cap exhaustion (M3-F2.6 circuit breaker): X-RateLimit-Remaining
    = 0 — no amount of retrying succeeds until the budget window resets, so
    this is NOT retryable. Carries the provider's reset timestamp for the
    UI/log pause message. The worker's breaker catches this type and pauses
    the whole document instead of burning one doomed retry per page."""

    def __init__(self, message: str, reset_at: str | None) -> None:
        super().__init__(code="rate_limit_daily", message=message, retryable=False)
        self.reset_at = reset_at


def _pace() -> None:
    """Sleep until the minimum interval since the last request has passed."""
    global _last_request_at
    interval = 60.0 / max(settings.RATE_LIMIT_RPM, 1)
    if _last_request_at is not None:
        elapsed = time.monotonic() - _last_request_at
        if elapsed < interval:
            time.sleep(interval - elapsed)
    _last_request_at = time.monotonic()


def _request_embeddings(texts: list[str]) -> dict[str, Any]:
    """One POST to OpenRouter's OpenAI-style /embeddings endpoint.

    Network/transport failures and 5xx are retryable (provider-side hiccups);
    4xx (bad model id, bad key, bad payload) are permanent — retrying cannot
    fix a configuration error.
    """
    _pace()
    headers = {
        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
        # OpenRouter asks apps to identify themselves (their dashboard ranking).
        "X-Title": "PaperTrail",
    }
    payload = {"model": settings.EMBEDDING_MODEL, "input": texts}
    url = f"{settings.OPENROUTER_BASE_URL.rstrip('/')}/embeddings"

    try:
        response = httpx.post(url, headers=headers, json=payload, timeout=REQUEST_TIMEOUT_SECONDS)
    except (httpx.TimeoutException, httpx.TransportError) as exc:
        raise OpenRouterError(
            "openrouter_unreachable",
            f"OpenRouter embeddings request failed: {exc}",
            retryable=True,
        ) from exc

    if response.status_code == 429:
        # Budget-aware classification (M3-F2.6, fixed after the live miss):
        # the BODY is the PRIMARY signal — OpenRouter's free-tier 429s don't
        # carry reliable remaining headers, but the body names the limit
        # verbatim ("Rate limit exceeded: free-models-per-day"). Headers
        # (remaining == 0) stay as the secondary signal. Daily → RateLimitDaily
        # (the worker's circuit breaker pauses the document); burst → transient.
        classification = classify_rate_limit(
            response.headers.get("x-ratelimit-remaining"),
            response.text,
        )
        reset_header = response.headers.get("x-ratelimit-reset")
        if classification == "daily":
            raise RateLimitDaily(
                f"OpenRouter daily rate limit exhausted (resets at {reset_header or 'unknown'}).",
                reset_header,
            )
        raise OpenRouterError(
            "openrouter_rate_limited",
            "OpenRouter returned 429 (rate limited).",
            retryable=True,
        )
    if response.status_code >= 500:
        raise OpenRouterError(
            "openrouter_server_error",
            f"OpenRouter returned HTTP {response.status_code}.",
            retryable=True,
        )
    if response.status_code >= 400:
        raise OpenRouterError(
            "openrouter_http_error",
            f"OpenRouter returned HTTP {response.status_code}: {response.text[:500]}",
            retryable=False,
        )

    body = response.json()
    if "data" not in body:
        raise OpenRouterError(
            "openrouter_bad_response",
            f"OpenRouter response has no 'data' field: {str(body)[:300]}",
            retryable=False,
        )
    return body


def embed_chunks(texts: list[str]) -> tuple[list[list[float]], int]:
    """Embed a batch of texts; return (vectors, tokens_used).

    All chunks of a page go in ONE request (spec 05 batching rule). The
    vectors are validated dimension-by-dimension against settings.EMBED_DIM —
    the exact match protects the vector(2048) column (V4) from silent
    truncation/padding by a differently-configured model.
    """
    if not texts:
        return [], 0

    if not settings.EMBEDDING_MODEL or not settings.OPENROUTER_API_KEY:
        raise OpenRouterError(
            "openrouter_not_configured",
            "EMBEDDING_MODEL / OPENROUTER_API_KEY are not set — cannot embed.",
            retryable=False,
        )

    for attempt in range(1, MAX_429_RETRIES + 2):   # 1 initial + 2 retries
        try:
            body = _request_embeddings(texts)
        except OpenRouterError as exc:
            if exc.code == "openrouter_rate_limited" and attempt <= MAX_429_RETRIES:
                wait = RETRY_WAIT_SECONDS[min(attempt - 1, len(RETRY_WAIT_SECONDS) - 1)]
                logger.warning(
                    "OpenRouter 429 — waiting %ss before retry %s/%s",
                    wait, attempt, MAX_429_RETRIES,
                )
                time.sleep(wait)
                continue
            raise

        returned = body["data"]
        if len(returned) != len(texts):
            raise OpenRouterError(
                "openrouter_bad_response",
                f"Expected {len(texts)} embeddings, OpenRouter returned {len(returned)}.",
                retryable=False,
            )

        vectors = [entry["embedding"] for entry in returned]
        for position, vector in enumerate(vectors):
            if len(vector) != settings.EMBED_DIM:
                raise OpenRouterError(
                    "openrouter_dimension_mismatch",
                    f"Embedding at position {position} has {len(vector)} dimensions; "
                    f"schema expects {settings.EMBED_DIM} (EMBED_DIM).",
                    retryable=False,
                )

        tokens_used = int(body.get("usage", {}).get("total_tokens", 0))
        logger.info(
            "Embedded %s chunk(s) in one batch (%s tokens used)", len(texts), tokens_used
        )
        return vectors, tokens_used

    raise OpenRouterError(  # pragma: no cover — loop always returns or raises
        "openrouter_rate_limited",
        "OpenRouter stayed rate-limited after all retries.",
        retryable=True,
    )
