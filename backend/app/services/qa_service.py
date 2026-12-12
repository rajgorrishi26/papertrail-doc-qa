"""Q&A question answering (M3 Feature 1) — text path + refusal protocol.

Implements spec 06 steps 1, 3, 5 (text-path subset), 7, 8:
    route (rule-based) → embed the question (Feature 3 client) → vector +
    keyword retrieval (top 20 each) → RRF merge → top 8 evidence → OpenRouter
    chat DRAFT (streamed) with [n] citation markers → [[INSUFFICIENT_EVIDENCE]]
    refusal protocol → query_logs written (inserted at start so the SSE meta
    event carries the real id; completed before the done event).

SCOPE MARKERS (per the LEAD's assignment):
  * table routing/SQL path → M3-F2 (route_question always returns "text" now)
  * reranker → M3-F2
  * citation verification + citations rows → M3-F3 (the SSE contract already
    carries the citations event, sent empty, so the frontend can rely on the
    event order from day one)

SSE NOTE (spec 04): the stream IS the contract — the response envelope does
NOT wrap SSE. Event order: meta → evidence → delta* → [error] → citations →
done; done is ALWAYS emitted, even after an internal error.
"""

import asyncio
import json
import logging
import time
from typing import Any, AsyncGenerator

import httpx

from app.core.config import settings
from app.core.errors import NotFoundError
from app.db.gateway import aexecute_query
from app.services.embedding_service import embed_chunks

logger = logging.getLogger(__name__)

# --- Retrieval constants (spec 06 step 2, text branch) ---
VECTOR_TOP_K = 20
KEYWORD_TOP_K = 20
EVIDENCE_TOP_K = 8
RRF_K = 60   # standard RRF constant: dampens rank differences between lists

# --- Refusal protocol (spec 06 step 3, verbatim marker) ---
INSUFFICIENT_MARKER = "[[INSUFFICIENT_EVIDENCE]]"
REFUSAL_MESSAGE = "I cannot answer this question from the documents in your library."
NO_DOCUMENTS_MESSAGE = "No processed documents are available to answer from — upload a document first."

# System prompt contract (spec 06 step 3 — requirements enforced verbatim).
SYSTEM_PROMPT = """You are a citation-verified document assistant.

Rules (must be followed exactly):
1. Answer ONLY from the numbered evidence items provided.
2. End every claim/sentence containing a fact or number with a citation marker [n] pointing at the evidence item number.
3. If the evidence is insufficient to answer: reply with exactly [[INSUFFICIENT_EVIDENCE]] on its own line and nothing else — never invent content.
4. Do arithmetic only on numbers present in the evidence."""


def route_question(question: str) -> str:
    """Classify the question: 'table' | 'text' | 'both'.

    M3-F2 lands the numeric-intent rules (metric words, comparisons,
    aggregations → table path). Until then every question takes the text
    path — wasted retrieval is cheap, a wrong path costs the answer (spec 06).
    """
    return "text"


class _InsufficientMarkerFilter:
    """Withhold any streamed tail that could still grow into the refusal
    marker, so the marker NEVER reaches the client in fragments — the
    backend replaces it with the refusal message (spec 06).

    Mechanism: keep the longest suffix of the accumulated text that is a
    prefix of [[INSUFFICIENT_EVIDENCE]] in a buffer; emit everything before
    it. Once the full marker appears, latch refused and swallow the rest
    (spec: the marker stands alone — anything after it is model noise).
    A partial prefix that never completes is literal text (e.g. a genuine
    "[[") and is flushed at finish().
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._refused = False

    def feed(self, text: str) -> str:
        """Return the part of `text` safe to emit to the client."""
        if self._refused:
            return ""   # marker seen — swallow remaining model output
        combined = self._buffer + text

        marker_index = combined.find(INSUFFICIENT_MARKER)
        if marker_index != -1:
            self._refused = True
            self._buffer = ""
            return combined[:marker_index]

        # Withhold the longest suffix that is still a marker prefix.
        for keep in range(min(len(combined), len(INSUFFICIENT_MARKER) - 1), 0, -1):
            if INSUFFICIENT_MARKER.startswith(combined[-keep:]):
                self._buffer = combined[-keep:]
                return combined[:-keep]
        return combined

    def finish(self) -> tuple[str, bool]:
        """Stream ended: (any withheld literal text to emit, refused?)."""
        return self._buffer, self._refused


def _sse(event: str, payload: dict[str, Any]) -> str:
    """One SSE frame in the spec-04 wire format (the stream IS the contract)."""
    return f"event: {event}\ndata: {json.dumps(payload, default=str)}\n\n"


def build_evidence_prompt(evidence: list[dict[str, Any]]) -> str:
    """Numbered evidence blocks with provenance headers (spec 06 step 3)."""
    blocks = []
    for index, item in enumerate(evidence, start=1):
        header = f"[{index}] Document: {item['doc_filename']} · Page {item['page_number']}"
        blocks.append(f"{header}\n{item['content']}")
    return "Evidence items:\n\n" + "\n\n".join(blocks)


async def _has_processed_documents() -> bool:
    """Spec 06 edge case: refuse immediately when nothing is processed."""
    documents = await aexecute_query("read", "fn_documents_list", {})
    return any(doc["status"] in ("ready", "partial") for doc in documents)


async def _gather_evidence(question: str) -> tuple[list[dict[str, Any]], int]:
    """Vector + keyword retrieval → RRF merge → top-8 evidence items.

    Returns (evidence, embedding_tokens_used)."""
    vectors, embedding_tokens = await asyncio.to_thread(embed_chunks, [question])
    query_embedding_text = json.dumps(vectors[0])   # pgvector's '[0.1,...]' literal

    vector_rows, keyword_rows = await asyncio.gather(
        aexecute_query(
            "read",
            "fn_chunks_vector_search",
            {"p_query_embedding": query_embedding_text, "p_limit": VECTOR_TOP_K},
        ),
        aexecute_query(
            "read",
            "fn_chunks_keyword_search",
            {"p_query": question, "p_limit": KEYWORD_TOP_K},
        ),
    )

    # Reciprocal Rank Fusion (spec 06): score = Σ 1/(k + rank) over each
    # list the chunk appears in. k=60 is the standard constant — it keeps
    # the two lists comparable without rescaling their different metrics.
    fused: dict[int, dict[str, Any]] = {}
    for rows in (vector_rows, keyword_rows):
        for row in rows:
            chunk_id = row["chunk_id"]
            score = 1.0 / (RRF_K + row["rank"])
            if chunk_id in fused:
                fused[chunk_id]["score"] += score
            else:
                fused[chunk_id] = {"row": row, "score": score}

    ranked = sorted(fused.values(), key=lambda entry: entry["score"], reverse=True)
    evidence = []
    for entry in ranked[:EVIDENCE_TOP_K]:
        row = entry["row"]
        evidence.append({
            "chunk_id": row["chunk_id"],
            "document_id": row["document_id"],
            "doc_filename": row["doc_filename"],
            "page_number": row["page_number"],
            "kind": row["kind"],
            "bbox": row["bbox"],
            "content": row["content"],
            "score": round(entry["score"], 6),
        })
    return evidence, embedding_tokens


async def _stream_chat(
    question: str,
    evidence: list[dict[str, Any]],
    usage_out: dict[str, int],
) -> AsyncGenerator[str, None]:
    """Yield answer text deltas from OpenRouter's streamed chat completion.

    Fills usage_out with token accounting (prompt/completion tokens) —
    provider usage when present, otherwise an honest chars/4 estimate
    (the standard rough heuristic — documented, not silent).

    SSE parsing notes (OpenAI-compatible wire format): lines come as
    'data: <json>' with a final 'data: [DONE]' sentinel; each JSON chunk
    carries choices[0].delta.content; when stream_options include_usage is
    requested, the LAST chunk carries usage instead of a choice. Errors are
    raised as plain Exceptions — ask_question converts them to an SSE error
    event.
    """
    payload = {
        "model": settings.CHAT_MODEL,
        "stream": True,
        "stream_options": {"include_usage": True},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Question: {question}\n\n{build_evidence_prompt(evidence)}",
            },
        ],
    }
    headers = {
        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
        "X-Title": "PaperTrail",
    }
    url = f"{settings.OPENROUTER_BASE_URL.rstrip('/')}/chat/completions"

    usage: dict[str, Any] = {}
    async with httpx.AsyncClient(timeout=60.0) as client:
        async with client.stream("POST", url, headers=headers, json=payload) as response:
            if response.status_code >= 400:
                body = (await response.aread()).decode(errors="replace")
                raise RuntimeError(f"OpenRouter chat HTTP {response.status_code}: {body[:500]}")
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data_str = line[len("data:"):].strip()
                if data_str == "[DONE]":
                    break
                chunk = json.loads(data_str)
                if chunk.get("usage"):
                    usage = chunk["usage"]   # arrives on the final chunk
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                content = delta.get("content")
                if content:
                    yield content

    if usage:
        usage_out["prompt_tokens"] = int(usage.get("prompt_tokens", 0))
        usage_out["completion_tokens"] = int(usage.get("completion_tokens", 0))
    else:
        usage_out["prompt_tokens"] = len(json.dumps(payload)) // 4
        usage_out["completion_tokens"] = 0


async def ask_question(question: str) -> AsyncGenerator[str, None]:
    """The whole SSE answer flow: meta → evidence → delta* → citations → done.

    The query_logs row is INSERTED before the meta event (so meta carries the
    real query_log_id) and COMPLETED before the done event (spec 06 step 5).
    done is always emitted — even after an internal error (spec 04).
    """
    started = time.monotonic()
    route = route_question(question)

    log_rows = await aexecute_query(
        "write",
        "sp_queries_log",
        {"p_owner_id": None, "p_question": question, "p_route": route},  # owner: M1A
    )
    query_id = log_rows[0]["p_query_log_id"]

    yield _sse("meta", {"query_id": query_id, "route": route})

    answer_parts: list[str] = []
    tokens_in = 0
    tokens_out = 0
    refused = False

    try:
        evidence, embedding_tokens = await _gather_evidence(question)
        tokens_in += embedding_tokens

        # Evidence event carries PROVENANCE only — full content stays in the
        # prompt (the UI shows "looking at…" cards, not walls of text).
        yield _sse("evidence", [
            {key: item[key] for key in
             ("chunk_id", "document_id", "doc_filename", "page_number", "kind", "bbox")}
            for item in evidence
        ])

        if not evidence:
            # Spec 06 refusal protocol: no evidence → explicit refusal,
            # streamed like any answer (never invented content).
            refused = True
            yield _sse("delta", {"text": REFUSAL_MESSAGE})
            answer_parts.append(REFUSAL_MESSAGE)
        else:
            filter_ = _InsufficientMarkerFilter()
            chat_usage: dict[str, int] = {}
            async for delta_text in _stream_chat(question, evidence, chat_usage):
                safe_text = filter_.feed(delta_text)
                if safe_text:
                    answer_parts.append(safe_text)
                    yield _sse("delta", {"text": safe_text})
            tail, refused = filter_.finish()
            if tail:
                answer_parts.append(tail)
                yield _sse("delta", {"text": tail})
            if refused:
                # Backend replaces the marker with the user-facing refusal.
                yield _sse("delta", {"text": REFUSAL_MESSAGE})
                answer_parts.append(REFUSAL_MESSAGE)
            tokens_in += chat_usage["prompt_tokens"]
            tokens_out = chat_usage["completion_tokens"]

        # Citations event: placeholder empty list in this feature — the
        # verified citation list arrives with M3-F3 (contract is complete now).
        yield _sse("citations", [])

    except Exception:
        # Spec 04: an internal error emits an error event instead of further
        # deltas, then done — the stream NEVER hangs without a done.
        logger.exception("Query %s failed mid-stream", query_id)
        yield _sse("error", {
            "code": "internal_error",
            "message": "Something went wrong while answering. Please try again.",
        })

    latency_ms = int((time.monotonic() - started) * 1000)
    await aexecute_query(
        "write",
        "sp_queries_complete",
        {
            "p_query_log_id": query_id,
            "p_answer": "".join(answer_parts),
            "p_refused": refused,
            "p_tokens_in": tokens_in,
            "p_tokens_out": tokens_out,
            "p_latency_ms": latency_ms,
        },
    )
    yield _sse("done", {
        "refused": refused,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "latency_ms": latency_ms,
    })


async def list_queries(limit: int, offset: int) -> list[dict[str, Any]]:
    """Recent queries, newest first (shape owned by fn_queries_recent)."""
    return await aexecute_query(
        "read",
        "fn_queries_recent",
        {"p_limit": limit, "p_offset": offset},
    )


async def get_query(query_log_id: int) -> dict[str, Any]:
    """One full query entry; unknown/soft-deleted id → 404 envelope."""
    rows = await aexecute_query("read", "fn_query_get", {"p_query_log_id": query_log_id})
    if not rows:
        raise NotFoundError("query_not_found", f"No query with id {query_log_id}.")
    return rows[0]
