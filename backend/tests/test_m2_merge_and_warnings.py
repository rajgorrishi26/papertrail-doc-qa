"""M2 pure-logic tests: the five warning kinds + the split-table merge verdict.

WHY pure-logic with no DB (spec 09 M2: "all 5 warning kinds at least in
tests"): the warning BUILDERS and the merge DECISION are extracted into
worker/tasks/quality_gate.py precisely so the full warning surface and the
merge semantics can be exercised without real multi-page table PDFs, a
running Postgres, or the celery/docling stack. process_page uses these same
builders on the production path — these tests exercise the real code.

Runs under pytest (pytest backend/tests/test_m2_merge_and_warnings.py) AND
standalone (python backend/tests/test_m2_merge_and_warnings.py) — the
__main__ runner below exists because the dev machine has no pytest.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from worker.tasks.quality_gate import (  # noqa: E402 — path set above
    classify_rate_limit,
    figure_without_caption_warning,
    merge_verdict,
    ocr_confidence_warning,
    other_warning,
    split_table_warning,
    unparseable_section_warning,
)


def test_split_table_warning_shape():
    warning = split_table_warning(12, 3, 4, "column count differs: 4 vs 3")
    assert warning["kind"] == "split_table"
    assert warning["page_number"] == 12
    assert "ambiguous" in warning["message"]
    assert "column count differs: 4 vs 3" in warning["message"]


def test_low_confidence_ocr_warning_shape():
    # The raw builder is exercised through the producer boundary below; this
    # test uses the boundary with a deep-below-threshold score to check the
    # message shape (threshold rendered, page attached).
    warning = ocr_confidence_warning(7, 0.42)
    assert warning["kind"] == "low_confidence_ocr"
    assert warning["page_number"] == 7
    assert "0.42" in warning["message"]
    assert "0.50" in warning["message"]


def test_unparseable_section_warning_shape():
    warning = unparseable_section_warning(9)
    assert warning["kind"] == "unparseable_section"
    assert warning["page_number"] == 9
    assert "no extractable" in warning["message"]


def test_figure_without_caption_warning_shape():
    warning = figure_without_caption_warning(3)
    assert warning["kind"] == "figure_without_caption"
    assert warning["page_number"] == 3
    assert "caption" in warning["message"]


def test_other_warning_shape():
    warning = other_warning(5, "unexpected extraction artifact")
    assert warning["kind"] == "other"
    assert warning["page_number"] == 5
    assert warning["message"] == "unexpected extraction artifact"


def test_all_five_warning_kinds_are_distinct_and_present():
    kinds = {
        split_table_warning(1, 1, 2, "x")["kind"],
        ocr_confidence_warning(1, 0.1)["kind"],
        unparseable_section_warning(1)["kind"],
        figure_without_caption_warning(1)["kind"],
        other_warning(1, "x")["kind"],
    }
    assert kinds == {
        "split_table",
        "low_confidence_ocr",
        "unparseable_section",
        "figure_without_caption",
        "other",
    }


def test_merge_verdict_merge_when_headerless_and_matching_cols():
    prev = {"n_cols": 4}
    current = {"n_cols": 4, "has_header_row": False}
    assert merge_verdict(prev, current) == "merge"


def test_merge_verdict_warning_when_headerless_but_cols_differ():
    prev = {"n_cols": 3}
    current = {"n_cols": 5, "has_header_row": False}
    assert merge_verdict(prev, current) == "warning"


def test_merge_verdict_none_when_current_has_own_header():
    prev = {"n_cols": 4}
    current = {"n_cols": 4, "has_header_row": True}
    assert merge_verdict(prev, current) == "none"


def test_merge_verdict_none_without_a_previous_table():
    assert merge_verdict(None, {"n_cols": 4, "has_header_row": False}) == "none"


def test_merge_verdict_none_when_current_table_missing():
    assert merge_verdict({"n_cols": 4}, None) == "none"


def test_ocr_confidence_warning_boundary():
    # The boundary is the PRODUCER behavior (review NIT 7): 0.49 warns,
    # exactly 0.5 stays quiet, absent score = "not OCR'd" stays quiet.
    below = ocr_confidence_warning(2, 0.49)
    assert below is not None
    assert below["kind"] == "low_confidence_ocr"
    assert below["page_number"] == 2
    assert ocr_confidence_warning(2, 0.5) is None
    assert ocr_confidence_warning(2, 0.9) is None
    assert ocr_confidence_warning(2, None) is None


def test_classify_rate_limit_daily_via_body_phrase():
    # The live miss: free-tier 429s carry NO usable remaining headers — the
    # BODY names the limit ("free-models-per-day"). Body phrase alone must
    # classify daily even with headers absent.
    assert (
        classify_rate_limit(None, '{"error":"Rate limit exceeded: free-models-per-day"}')
        == "daily"
    )


def test_classify_rate_limit_daily_via_zero_remaining():
    # Secondary signal: usable headers saying remaining = 0 → daily.
    assert classify_rate_limit("0", '{"error":"Quota exceeded"}') == "daily"


def test_classify_rate_limit_burst_via_headers():
    # Per-minute burst: remaining > 0, body has no daily phrase → transient.
    assert classify_rate_limit("5", "Rate limit exceeded, try again soon") == "burst"


def test_classify_rate_limit_unparseable_signals_resolve_burst():
    # Wrong "daily" pauses a healthy document; wrong "burst" wastes one retry
    # cycle — ambiguity must resolve to burst (documented in quality_gate).
    assert classify_rate_limit("not-a-number", '{"error":"hmm"}') == "burst"
    assert classify_rate_limit(None, None) == "burst"


if __name__ == "__main__":
    failures = 0
    for name, func in sorted(globals().items()):
        if name.startswith("test_") and callable(func):
            try:
                func()
                print(f"PASS {name}")
            except AssertionError as exc:
                failures += 1
                print(f"FAIL {name}: {exc}")
    print(f"{failures} failure(s)")
    sys.exit(1 if failures else 0)
