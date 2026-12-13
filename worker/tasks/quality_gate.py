"""Pure quality-gate logic for the ingestion worker (M2, spec 05).

Warning-dict builders + the split-table merge verdict — deliberately free of
celery/docling/DB imports so the whole decision surface is testable without
the heavy stack (spec 09 M2: "all 5 warning kinds at least in tests" must not
require real multi-page table PDFs). process_page imports and USES these
builders on the production path — the tests exercise the same code that runs
for real, not a parallel copy.
"""

# spec 05: "OCR mean confidence below threshold" → warning. The spec names
# no number; 0.5 means the model was guessing on half the words — flagging
# below it is conservative and keeps clean scans quiet.
LOW_CONFIDENCE_OCR_THRESHOLD = 0.5

# OpenRouter's free-tier 429 BODY names the exhausted limit verbatim
# ("Rate limit exceeded: free-models-per-day"). WHY the body is the PRIMARY
# signal: the per-limit headers (x-ratelimit-remaining) are unreliable/absent
# on this tier — a live incident burned 7 pages of retries because the
# classifier trusted headers that never said "0". (Kept in this pure module
# so the boundary is testable without httpx — same pattern as the other
# decision logic here.)
DAILY_CAP_BODY_PHRASE = "free-models-per-day"


def classify_rate_limit(remaining_header, body_text):
    """Classify a 429: "daily" (cap exhausted — retrying is futile until the
    window resets, the circuit breaker must pause) or "burst" (per-minute
    limit — transient, backoff+retry).

    Signals, in order: the BODY's daily-cap phrase (primary, reliable),
    then the remaining-headers == 0 check (secondary, when present).
    Unparseable/absent signals resolve to "burst" — a wrong "daily" pauses
    a healthy document, a wrong "burst" merely wastes one retry cycle.
    """
    if body_text and DAILY_CAP_BODY_PHRASE in body_text.lower():
        return "daily"
    if remaining_header is not None:
        try:
            if int(remaining_header) == 0:
                return "daily"
        except ValueError:
            pass
    return "burst"


def split_table_warning(page_number, prev_table_id, current_table_id, reason):
    """spec 05: table continues across a page break but the merge is
    ambiguous → keep BOTH tables (marked partial by the caller's procedure)
    and make the suspicion visible."""
    return {
        "kind": "split_table",
        "message": (
            f"Table on page {page_number} may continue the table "
            f"(#{prev_table_id}) from the previous page, but the merge was "
            f"ambiguous ({reason}) — both tables kept, marked partial."
        ),
        "page_number": page_number,
    }


def low_confidence_ocr_warning(page_number, confidence, threshold):
    """spec 05: OCR mean confidence below threshold → flagged, not discarded."""
    return {
        "kind": "low_confidence_ocr",
        "message": (
            f"OCR confidence {confidence:.2f} is below the {threshold:.2f} "
            "threshold — text may contain recognition errors."
        ),
        "page_number": page_number,
    }


def ocr_confidence_warning(page_number, confidence):
    """The PRODUCER-side boundary (spec 05 quality gate): returns the
    low_confidence_ocr warning when the score is present AND below
    LOW_CONFIDENCE_OCR_THRESHOLD, else None (score absent = page wasn't
    OCR'd — 'no data', not 'worst OCR'; exactly AT the threshold stays quiet)."""
    if confidence is None or confidence >= LOW_CONFIDENCE_OCR_THRESHOLD:
        return None
    return low_confidence_ocr_warning(page_number, confidence, LOW_CONFIDENCE_OCR_THRESHOLD)


def unparseable_section_warning(page_number):
    """spec 05: page processed but yielded no extractable content — the unit
    still completes; the absence is made visible instead of silent."""
    return {
        "kind": "unparseable_section",
        "message": "Page yielded no extractable text or tables.",
        "page_number": page_number,
    }


def figure_without_caption_warning(page_number):
    """spec 05/NFR2: a figure nobody can talk about is still made visible."""
    return {
        "kind": "figure_without_caption",
        "message": "Figure extracted without a caption.",
        "page_number": page_number,
    }


def other_warning(page_number, message):
    """Reserved for conditions that fit none of the four named kinds — the
    catch-all the data model requires (spec 03 warnings.kind)."""
    return {
        "kind": "other",
        "message": message,
        "page_number": page_number,
    }


def merge_verdict(prev, current):
    """Decide the split-table continuation verdict for page N (spec 05 step 5).

    Inputs are plain dicts (DB rows enriched by the caller):
      prev    = None, or {"n_cols": int}              (previous page's last table)
      current = None, or {"n_cols": int, "has_header_row": bool}
                                                        (this page's first table)

    Verdicts:
      "merge"   — previous table exists, the continuation table has NO header
                  row, and the column counts match → move the data cells.
                  WHY headerless = continuation: TableFormer reads ruled grids
                  reliably; a table starting mid-grid without a header row is
                  the strongest signal its grid belongs to the previous page's.
      "warning" — continuation SUSPECTED (no header row) but the column counts
                  disagree → keep both tables + split_table warning (cell
                  alignment across pages is exactly where merges go wrong).
      "none"    — no previous table, or the current table has its own header
                  row (an independent table — nothing to do).
    """
    if prev is None or current is None:
        return "none"
    if current.get("has_header_row"):
        return "none"
    if current.get("n_cols") == prev.get("n_cols"):
        return "merge"
    return "warning"
