"""Evaluation service (M7 / M6) — run the question bank through the REAL ask
flow and persist the graded results.

WHY the bank runs through the REAL production path (ask_question, the same
generator the SSE route serves) and not a mock: the suite must measure what
users actually experience — retrieval scoping, router behavior, model
answers, refusals — exactly as shipped.

Scoring (the runner's offline semantics, preserved):
  * traps ("REFUSE" expectations): pass = the answer refused;
  * everything else: the fraction of expected tokens present in the actual
    answer (comma/case-insensitive) — 0..1.
"""

import json
import logging
import time
from pathlib import Path
from typing import Any

from app.core.errors import AppError
from app.db.gateway import aexecute_query
from app.services.qa_service import ask_question

logger = logging.getLogger(__name__)

# The bank ships with the backend (committed) — the runner's offline copy
# (eval_runner.py) mirrors it; the JSON is the single source of truth here.
# 14 entries: 12 graded questions + 2 traps — the honesty headline needs
# proving (spec 09 M7: "traps mandatory" — the system must REFUSE what the
# documents don't contain).
# backend/eval/questions.json — from this file (backend/app/services/),
# THREE levels up reach the backend root (review BLOCKER 1: two levels
# landed inside backend/app/ where the bank does not exist).
_BANK_PATH = Path(__file__).resolve().parent.parent.parent / "eval" / "questions.json"

# Module-level run flag: the backend is a single process — a cheap guard
# against two admins clicking Run at once and doubling the API spend
# (12 real requests per run). Cleared in the finally block.
_eval_in_progress = False


def _load_bank() -> list[dict[str, Any]]:
    with open(_BANK_PATH, encoding="utf-8") as bank_file:
        bank = json.load(bank_file)
    return bank["questions"]


def _score(expected: str, actual: str, refused: bool, kind: str) -> float:
    """The runner's offline scoring, preserved verbatim for parity:
    traps pass by refusing; other kinds pass by expected-token presence."""
    if kind == "trap":
        return 1.0 if refused else 0.0
    flat = actual.replace(",", "").lower()
    wanted = [word for word in expected.replace(",", "").lower().split()]
    hits = sum(1 for word in wanted if word in flat)
    return round(hits / max(len(wanted), 1), 2)


async def run_evaluation(
    user: dict[str, Any],
    only_questions: list[str] | None = None,
) -> dict[str, Any]:
    """Run the bank through the real ask flow, persist rows, return the
    summary {total, passed, score, results} for the Eval screen.

    only_questions (TEST AID, admin tooling): a list of bank questions to
    run INSTEAD of the full bank — lets the lead/tester re-verify a few
    representative questions without burning the full 14-request budget.
    The admin Run button always passes None (the full bank)."""
    global _eval_in_progress
    if _eval_in_progress:
        raise AppError("eval_in_progress", "An evaluation run is already in progress.", 409)
    _eval_in_progress = True
    try:
        return await _run_bank(user, only_questions)
    finally:
        _eval_in_progress = False


async def _run_bank(
    user: dict[str, Any],
    only_questions: list[str] | None = None,
) -> dict[str, Any]:
    bank = _load_bank()
    if only_questions:
        bank = [entry for entry in bank if entry["question"] in only_questions]
    results: list[dict[str, Any]] = []
    passed = 0

    for question_entry in bank:
        question = question_entry["question"]
        expected = question_entry["expected_answer"]
        kind = question_entry["kind"]

        # The REAL ask flow (no streaming consumption needed by the caller —
        # we drain the generator and parse the frames like the SSE client).
        answer_parts: list[str] = []
        route = None
        refused = False
        tokens_in = 0
        tokens_out = 0
        error = ""
        question_started = time.monotonic()
        async for frame in ask_question(question, user):
            # The frames are FULL SSE frames ("event: delta\ndata: {...}\n\n")
            # — parse line-by-line exactly like lib/sse.js, with .strip() on
            # BOTH sides of the prefix cut (belt and braces: a " delta" with a
            # leading space must still match "delta"; the live run's NULL
            # answers + routes came from prefix/space mismatches).
            event = None
            data = None
            for raw_line in frame.split("\n"):
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith("event:"):
                    event = line[len("event:"):].strip()
                elif line.startswith("data:"):
                    data = line[len("data:"):].strip()
            if event is None or data is None:
                # An unmatched frame is a DIAGNOSTIC EVENT, not silence —
                # log it so a future parser regression is greppable (the
                # live run's NULL answers were invisible because this was).
                logger.warning("Eval run: unmatched SSE frame for %s: %.120s", question, frame)
                continue
            try:
                payload = json.loads(data)
            except ValueError:
                logger.warning("Eval run: unparseable data for %s: %.120s", question, data)
                continue
            if event == "delta":
                answer_parts.append(payload.get("text", ""))
            elif event == "meta":
                route = payload.get("route")
            elif event == "error":
                error = payload.get("message", "error")
            elif event == "done":
                refused = payload.get("refused", False)
                tokens_in = payload.get("tokens_in", 0)
                tokens_out = payload.get("tokens_out", 0)
            else:
                logger.warning("Eval run: unknown event '%s' for %s", event, question)
        latency_ms = int((time.monotonic() - question_started) * 1000)

        answer = "".join(answer_parts)
        score = _score(expected, answer, refused, kind)
        passed += 1 if score >= 0.5 else 0
        if error:
            # Per-question failures (q6/q14 in the live run died instantly)
            # must be greppable — the logs are the diagnosis surface since
            # eval_runs has no error column.
            logger.error("Eval question failed (%s): %s — error: %s", kind, question, error)

        results.append({
            "question": question,
            "expected_answer": expected,
            "actual_answer": answer[:400] or None,
            "route": route,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "latency_ms": latency_ms,
            "match_score": score,
            "kind": kind,
            "error": error or None,
        })

    # One batched insert (the import procedure is the established write path).
    await aexecute_query(
        "write",
        "sp_eval_runs_import",
        {"p_owner_id": user["user_id"], "p_rows": json.dumps(results)},
    )

    total = len(results)
    return {
        "total": total,
        "passed": passed,
        "score": round(sum(r["match_score"] for r in results) / total, 2) if total else 0,
        "results": results,
    }
