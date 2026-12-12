"""Per-page ingestion job (M1 Feature 2) — the worker half of spec 05.

One Celery task = one page = one checkpointed unit:
    claim (atomic) → load PDF bytes → Docling extract (prose / tables /
    figures) → store through ONE gateway write (idempotent replace) →
    complete → finalize document status.

Embeddings are Feature 3: chunks are stored with embedding NULL here.

WHY the DB owns the state machine (claim/fail/complete/finalize): the worker
process can crash or be killed at any instant (task_acks_late re-delivers).
Every step below is idempotent, so the next delivery re-claims the unit and
re-does the page — no double storage, no lost pages (spec 05 checkpointing).

Docling API shapes below are NOT guessed — they were verified by live runtime
introspection against docling 2.158.0 (see the LEAD's digest): texts are
TextItem{.text, .label, .prov[ProvenanceItem{page_no, bbox}]}, tables carry
TableData{table_cells[TableCell{start_row_offset_idx, text, column_header}]},
pages is a LIST of Page{page_no, size} matched by page_no, and bboxes convert
via bbox.to_top_left_origin(page_height).
"""

import hashlib
import io
import json
import logging
import re
import time
from pathlib import Path
from typing import Any

from app.db.gateway import execute_query
from app.services.embedding_service import OpenRouterError, RateLimitDaily, embed_chunks
from worker.celery_app import celery_app
from worker.tasks.docling_engine import get_converter
from worker.tasks.quality_gate import (
    figure_without_caption_warning,
    merge_verdict,
    ocr_confidence_warning,
    split_table_warning,
    unparseable_section_warning,
)

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
# spec 05: exponential backoff 10s → 60s → 300s. Index = attempt that just
# failed (attempt 1 fails → wait 10s, attempt 2 fails → wait 60s).
BACKOFF_SCHEDULE = [10, 60, 300]

# spec 05: prose chunks grouped to ~300–500 tokens. Words are a good enough
# token proxy for grouping (readable first; no tokenizer dependency).
CHUNK_TARGET_WORDS = 300

# Boilerplate labels are dropped from prose chunks; everything else —
# including unknown labels — is KEPT. WHY skip-list over keep-list: no
# content is ever silently dropped (spec NFR2); we only remove what we KNOW
# is page furniture, not whatever the extractor invents as a new label.
SKIP_LABELS = {"page_header", "page_footer", "footnote"}


def _is_retryable(exc: Exception) -> bool:
    """Classify failures: transient (retry) vs permanent (give up).

    Retryable = infrastructure flakiness (timeouts, lost connections, OpenRouter
    rate limits/server errors) where a second attempt plausibly succeeds.
    Everything else — corrupt PDFs, code bugs, config errors — fails
    permanently rather than burning 3 attempts.
    """
    # OpenRouter failures carry their own verdict (429/5xx/network → retryable;
    # bad key/model/dimensions → not) — trust the client's classification.
    if isinstance(exc, OpenRouterError):
        return exc.retryable
    # Missing version file is unhealable — retrying cannot make the row or
    # the file appear. Check BEFORE the OSError branch: FileNotFoundError
    # IS an OSError subclass, and without this guard it would burn all 3
    # attempts on a condition no attempt can fix.
    if isinstance(exc, FileNotFoundError):
        return False
    return isinstance(exc, (TimeoutError, ConnectionError, OSError))


def _parse_numeric(value_text: str | None) -> float | None:
    """Best-effort numeric parse of a cell value (spec 05: NULL if not numeric).

    Handles the common financial formats: thousand separators, currency
    symbols, and accounting negatives like "(1,200.50)". Non-numeric text
    (labels, dates-as-strings) returns None — that's data, not an error.
    """
    if not value_text:
        return None
    cleaned = value_text.strip()
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    cleaned = cleaned.strip("()").replace(",", "").replace(" ", "")
    cleaned = re.sub(r"[^0-9.\-]", "", cleaned)
    if not cleaned or cleaned in {"-", ".", "-."}:
        return None
    try:
        number = float(cleaned)
    except ValueError:
        return None
    return -number if negative else number


def _bbox_to_xywh(bbox: Any, page_height: float | None) -> dict[str, float] | None:
    """Docling BoundingBox → our {x, y, w, h} jsonb shape (top-left origin).

    Docling bboxes are bottom-left origin by default; the highlight overlay
    and citations work top-left. Docling ships the exact converter we need —
    bbox.to_top_left_origin(page_height) — so we use it instead of hand-
    flipping axes. Without a page height there is no honest conversion.
    """
    if bbox is None or page_height is None:
        return None
    top_left = bbox.to_top_left_origin(page_height)
    return {
        "x": float(top_left.l),
        "y": float(top_left.t),
        "w": float(top_left.r) - float(top_left.l),
        "h": float(top_left.b) - float(top_left.t),
    }


def _group_chunks(text_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group adjacent text blocks into ~300+ word chunks (spec 05: 300–500).

    Adjacent blocks are concatenated in reading order; the chunk keeps the
    bbox of its FIRST block (spec 05: "bbox of first block kept") so a
    citation jumps to where the passage starts. kind comes from the first
    block too — a caption that opens a passage labels the whole chunk.
    """
    grouped: list[dict[str, Any]] = []
    buffer: list[dict[str, Any]] = []

    for item in text_items:
        content = (item["content"] or "").strip()
        if not content:
            continue
        buffer.append(item)
        words = sum(len(b["content"].split()) for b in buffer)
        if words >= CHUNK_TARGET_WORDS:
            grouped.append({
                "content": " ".join(b["content"] for b in buffer),
                "bbox": buffer[0]["bbox"],
                "kind": buffer[0].get("kind", "prose"),
            })
            buffer = []

    if buffer:  # flush the tail — even short final chunks are content
        grouped.append({
            "content": " ".join(b["content"] for b in buffer),
            "bbox": buffer[0]["bbox"],
            "kind": buffer[0].get("kind", "prose"),
        })
    return grouped


def _extract_page(pdf_bytes: bytes, page_number: int, figures_dir: Path) -> dict[str, Any]:
    """Run Docling on ONE page and build the store_page payloads.

    Returns the JSON-ready payload dict for sp_ingestion_store_page (the
    task json.dumps-es each collection). The only disk write is figure
    images; all content goes to the DB through the single gateway call.
    """
    from docling_core.types.io import DocumentStream  # verified import path

    stream = DocumentStream(name="original.pdf", stream=io.BytesIO(pdf_bytes))
    result = get_converter().convert(
        stream,
        raises_on_error=True,
        page_range=(page_number, page_number),  # 1-based, inclusive (verified)
    )
    doc = result.document

    # result.pages is a LIST of Page{page_no, size} — page_range yields only
    # the requested page, so match by page_no, never by index.
    page_item = next((p for p in result.pages if p.page_no == page_number), None)
    page_height = float(page_item.size.height) if page_item is not None else None

    def _on_this_page(prov_list: Any) -> bool:
        """True when an item's first provenance entry sits on OUR page."""
        return bool(prov_list) and int(prov_list[0].page_no) == page_number

    # --- prose -----------------------------------------------------------------
    text_items: list[dict[str, Any]] = []
    for item in doc.texts:
        if not _on_this_page(item.prov):
            continue
        if item.label in SKIP_LABELS:   # page furniture only — see SKIP_LABELS
            continue
        text_items.append({
            "content": item.text,
            "bbox": _bbox_to_xywh(item.prov[0].bbox, page_height),
            # chunks.kind comes from the spec's enum: caption items keep their
            # identity, everything else is prose.
            "kind": "caption" if item.label == "caption" else "prose",
        })

    chunk_rows = [
        # Defensive .get: every chunk payload MUST carry kind (the store
        # procedure reads items->>'kind') — a missing key must degrade to
        # 'prose', never KeyError the task.
        {"content": c["content"], "bbox": c["bbox"], "kind": c.get("kind", "prose"), "confidence": 1.0}
        for c in _group_chunks(text_items)
    ]

    # --- tables ------------------------------------------------------------------
    table_rows: list[dict[str, Any]] = []
    for table_item in doc.tables:
        if not _on_this_page(table_item.prov):
            continue
        table_data = table_item.data
        n_rows = int(table_data.num_rows)
        n_cols = int(table_data.num_cols)

        # Header labels: cells flagged column_header=True first (authoritative
        # when Docling detects them), spanning cells fill their whole column
        # range. WHY the map at all: the SQL answer path keys on column_name
        # — without propagation the table path is dead (the live incident:
        # 16 cells stored with column_name NULL → every generated query
        # matched nothing → refusal).
        header_by_col: dict[int, str] = {}
        for cell in table_data.table_cells:
            if cell.column_header:
                start = int(cell.start_col_offset_idx)
                end = max(int(cell.end_col_offset_idx), start + 1)
                text = (cell.text or "").strip()
                if text:
                    for col in range(start, end):
                        header_by_col.setdefault(col, text)
        # Fallback: our model defines row_index 0 as THE header row (spec 03)
        # even when Docling's structure model doesn't flag headers (plain
        # ruled grids often don't) — unlabeled columns take row 0's text.
        for cell in table_data.table_cells:
            if int(cell.start_row_offset_idx) == 0:
                col = int(cell.start_col_offset_idx)
                text = (cell.text or "").strip()
                if text and col not in header_by_col:
                    header_by_col[col] = text

        cell_rows: list[dict[str, Any]] = []
        for cell in table_data.table_cells:
            value_text = (cell.text or "").strip()
            col = int(cell.start_col_offset_idx)
            cell_rows.append({
                "row_index": int(cell.start_row_offset_idx),   # 0 = header row (spec 03)
                "col_index": col,
                "column_name": header_by_col.get(col) or None,
                "value_text": value_text or None,
                "value_numeric": _parse_numeric(value_text),
                "page_number": page_number,
            })

        title = (table_item.caption_text(doc) or "").strip() or None
        table_rows.append({
            "title": title,
            "page_start": page_number,
            "page_end": page_number,   # cross-page merge is the M2 split-table rule
            "n_rows": n_rows,
            "n_cols": n_cols,
            "markdown": table_item.export_to_markdown(doc=doc),
            "status": "parsed",
            "confidence": 1.0,
            "warning": None,
            # Continuation signal for the split-table merge verdict (spec 05
            # step 5): a table WITHOUT any flagged header row may be the tail
            # of the previous page's grid. Stored in the payload only — the
            # store procedure ignores unknown keys.
            "has_header_row": any(cell.column_header for cell in table_data.table_cells),
            "cells": cell_rows,
        })

    # --- figures -------------------------------------------------------------------
    figure_rows: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    pictures_on_page = 0
    for index, picture_item in enumerate(doc.pictures):
        if not _on_this_page(picture_item.prov):
            continue
        pictures_on_page += 1

        image = picture_item.get_image(doc)  # verified: PIL image or None
        if image is None:
            continue  # no embedded raster — nothing honest to store

        figures_dir.mkdir(parents=True, exist_ok=True)
        target = figures_dir / f"page{page_number}_{index}.png"
        image.save(target, format="PNG")

        caption = (picture_item.caption_text(doc) or "").strip() or None
        figure_rows.append({
            "bbox": _bbox_to_xywh(picture_item.prov[0].bbox, page_height),
            "file_path": target.as_posix(),
            "caption": caption,
        })
        if caption is None:
            # NFR2: a figure nobody can talk about is still made visible.
            warnings.append(figure_without_caption_warning(page_number))

    # --- OCR confidence -------------------------------------------------------
    # Docling's ConfidenceReport carries REAL per-page scores (verified:
    # PageConfidenceScores{parse_score, layout_score, table_score, ocr_score},
    # 0.0–1.0). ocr_score measures OCR quality — we store it only when it is
    # actually present AND > 0: a 0.0/absent score means the page wasn't
    # OCR'd, which is "no data", not "worst possible OCR" (spec: don't invent).
    ocr_confidence = None
    page_scores = getattr(result.confidence, "pages", {}).get(page_number)
    if page_scores is not None:
        score = getattr(page_scores, "ocr_score", None)
        if score is not None and float(score) > 0:
            ocr_confidence = float(score)

    # --- page hash + quality gate ----------------------------------------------------
    # sha256 of the page's normalized text drives update-diffing (M2): only
    # changed pages get reprocessed. Normalization = collapse all whitespace,
    # so extraction-ordering artifacts don't produce phantom diffs.
    raw_text = " ".join(t["content"] for t in text_items)
    normalized = re.sub(r"\s+", " ", raw_text).strip()
    page_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest() if normalized else None

    if not text_items and not table_rows:
        # spec 05 no-silent-loss table: page processed, content genuinely
        # absent → warning + unit still 'done'.
        warnings.append(unparseable_section_warning(page_number))

    ocr_warning = ocr_confidence_warning(page_number, ocr_confidence)
    if ocr_warning is not None:
        # spec 05 quality gate: low-confidence OCR is flagged, not discarded.
        warnings.append(ocr_warning)

    # Scanned detection (LEAD-approved heuristic — Docling exposes no flag):
    # zero text survived extraction but the page carries images → it was
    # image-only, i.e. scanned. OCR confidence stays NULL when unavailable.
    return {
        "chunks": chunk_rows,
        "tables": table_rows,
        "figures": figure_rows,
        "warnings": warnings,
        "page_hash": page_hash,
        "is_scanned": not text_items and pictures_on_page > 0,
        "ocr_confidence": ocr_confidence,
    }


def _attempt_split_table_merge(
    document_id: int,
    version_no: int,
    page_number: int,
    payloads: dict[str, Any],
) -> None:
    """spec 05 step 5: after storing page N, check whether its FIRST table is
    a continuation of page N-1's LAST table.

    WHY attempt-based with a warning fallback: TableFormer reads ruled grids
    reliably — the ambiguity is in CELL ALIGNMENT across pages, which no
    signal fully guarantees. Confirmed continuation merges (spec 05: move
    cells, extend page range); ambiguous ones keep BOTH tables (marked
    partial) plus a visible split_table warning — never silently dropped.
    """
    if page_number <= 1:
        return   # page 1 has no previous page to continue

    neighbors = execute_query(
        "read",
        "fn_ingestion_neighbor_tables",
        {
            "p_document_id": document_id,
            "p_version_no": version_no,
            "p_page_number": page_number,
        },
    )
    prev_row = next((row for row in neighbors if row["slot"] == "prev"), None)
    current_row = next((row for row in neighbors if row["slot"] == "current"), None)

    # has_header_row comes from THIS page's extraction payload (the first
    # table it produced) — the DB row alone can't tell flagged headers apart.
    first_payload = payloads["tables"][0] if payloads["tables"] else None
    current = None
    if current_row is not None and first_payload is not None:
        current = {"n_cols": current_row["n_cols"], "has_header_row": first_payload["has_header_row"]}
    prev = {"n_cols": prev_row["n_cols"]} if prev_row is not None else None

    verdict = merge_verdict(prev, current)
    if verdict == "merge" and prev_row is not None and current_row is not None:
        execute_query(
            "write",
            "sp_ingestion_merge_tables",
            {
                "p_prev_table_id": prev_row["table_id"],
                "p_current_table_id": current_row["table_id"],
            },
        )
        logger.info(
            "Split-table merge doc=%s: table %s merged into %s (pages %s..%s)",
            document_id, current_row["table_id"], prev_row["table_id"],
            prev_row["page_start"], current_row["page_end"],
        )
    elif verdict == "warning" and prev_row is not None and current_row is not None:
        reason = (
            f"column count differs: {current_row['n_cols']} vs {prev_row['n_cols']}"
        )
        warning = split_table_warning(page_number, prev_row["table_id"], current_row["table_id"], reason)
        execute_query(
            "write",
            "sp_ingestion_split_table_warning",
            {
                "p_document_id": document_id,
                "p_page_number": page_number,
                "p_prev_table_id": prev_row["table_id"],
                "p_current_table_id": current_row["table_id"],
                "p_message": warning["message"],
            },
        )
        logger.info("Split-table warning doc=%s page=%s: %s", document_id, page_number, reason)
    # verdict "none": independent table (or nothing to continue) — no action.


@celery_app.task(bind=True, max_retries=3)
def process_page(self, document_id: int, version_no: int, page_number: int) -> str:
    """Ingest one page of one document version (spec 05 worker loop)."""
    started = time.monotonic()
    logger.info(
        "Page job start doc=%s v=%s page=%s (delivery %s)",
        document_id, version_no, page_number, getattr(self.request, "retries", 0) + 1,
    )

    # Budget circuit breaker (M3-F2.6): sibling jobs of a PAUSED document
    # no-op immediately WITHOUT claiming — their pages stay 'pending', so
    # nothing is wasted and the resume wake re-dispatches them later.
    status_rows = execute_query(
        "read",
        "fn_ingestion_document_status",
        {"p_document_id": document_id},
    )
    if status_rows and status_rows[0]["status"] == "rate_limited":
        logger.info("Page job skipped doc=%s page=%s (circuit open — rate limited)", document_id, page_number)
        return "already_rate_limited"

    # 1) Atomic claim: flips pending→processing (+attempts, started_at) ONLY
    #    if claimable. A re-delivered job whose unit is already 'processing'
    #    or terminal exits here without touching anything.
    claim = execute_query(
        "write",
        "sp_ingestion_claim_unit",
        {"p_document_id": document_id, "p_version_no": version_no, "p_page_number": page_number},
    )
    outcome = claim[0] if claim else {}
    if not outcome.get("p_claimed"):
        logger.info("Page job skipped doc=%s page=%s (not claimable)", document_id, page_number)
        return "already_claimed"
    attempts = int(outcome["p_attempts"])

    # 2) The card reads 'processing' the moment any page is under work.
    execute_query(
        "write",
        "sp_ingestion_set_document_status",
        {"p_document_id": document_id, "p_status": "processing"},
    )

    try:
        # 3) Load the exact file bytes for THIS document version.
        file_rows = execute_query(
            "read",
            "fn_ingestion_get_version_file",
            {"p_document_id": document_id, "p_version_no": version_no},
        )
        if not file_rows:
            raise FileNotFoundError(f"No stored file for doc={document_id} v={version_no}")
        storage_path = file_rows[0]["storage_path"]
        pdf_bytes = Path(storage_path).read_bytes()

        # Figures land next to the PDF: storage/<hash16>/v1/figures/.
        figures_dir = Path(storage_path).parent / "figures"

        # 4) Extract + store EVERYTHING through one atomic write (idempotent
        #    replace — a redelivered page overwrites its old content).
        payloads = _extract_page(pdf_bytes, page_number, figures_dir)

        # 4b) Embed BEFORE storing — chunks reach the DB only WITH their
        # vectors. WHY: a NULL embedding is invisible to vector search
        # (spec 06 correctness), so a failed embed aborts the page (→ retry
        # path) instead of storing an unsearchable half. All chunks of the
        # page go in ONE batched request (spec 05). The "never re-embed
        # unless content changed" rule holds at the flow level: M2's update
        # flow reuses unchanged pages (page-hash diff) before this task runs.
        embeddings, tokens_used = embed_chunks(
            [chunk["content"] for chunk in payloads["chunks"]]
        )
        # Length guard before zipping: zip truncates silently, so a shorter
        # vector list would leave tail chunks with NULL embeddings — invisible
        # to vector search, silently violating spec 06's core invariant.
        # embed_chunks validates lengths itself, so a mismatch here means a
        # service bug → retryable error, never a half-embedded page.
        if len(embeddings) != len(payloads["chunks"]):
            raise OpenRouterError(
                "openrouter_bad_response",
                f"embed_chunks returned {len(embeddings)} vectors for "
                f"{len(payloads['chunks'])} chunks — refusing to store.",
                retryable=True,
            )
        for chunk, vector in zip(payloads["chunks"], embeddings):
            chunk["embedding"] = vector

        execute_query(
            "write",
            "sp_ingestion_store_page",
            {
                "p_document_id": document_id,
                "p_version_no": version_no,
                "p_page_number": page_number,
                "p_page_hash": payloads["page_hash"],
                "p_is_scanned": payloads["is_scanned"],
                "p_ocr_confidence": payloads["ocr_confidence"],
                "p_tokens_used": tokens_used,   # NFR1: per-document token ledger
                "p_chunks": json.dumps({"chunks": payloads["chunks"]}),
                "p_tables": json.dumps({"tables": payloads["tables"]}),
                "p_figures": json.dumps({"figures": payloads["figures"]}),
                "p_warnings": json.dumps(payloads["warnings"]),
            },
        )

        # 5) Split-table merge attempt (spec 05 step 5) — best-effort: the
        # page data is already stored, so a merge hiccup must not fail the
        # unit; it logs. Verdict logic lives in quality_gate (pure, tested).
        _attempt_split_table_merge(document_id, version_no, page_number, payloads)

        # 6) Complete + roll the document status up when this was the last page.
        # Elapsed seconds accumulate into documents.seconds_spent (NFR1).
        execute_query(
            "write",
            "sp_ingestion_complete_unit",
            {
                "p_document_id": document_id,
                "p_version_no": version_no,
                "p_page_number": page_number,
                "p_elapsed_seconds": time.monotonic() - started,
            },
        )
        finalize = execute_query(
            "write",
            "sp_ingestion_finalize_document",
            {"p_document_id": document_id, "p_version_no": version_no},
        )
        final_status = finalize[0]["p_final_status"] if finalize else None
        logger.info(
            "Page job done doc=%s page=%s duration=%.1fs chunks=%s tables=%s figures=%s%s",
            document_id, page_number, time.monotonic() - started,
            len(payloads["chunks"]), len(payloads["tables"]), len(payloads["figures"]),
            f" doc={final_status}" if final_status else "",
        )
        return "done"

    except RateLimitDaily as exc:
        # Budget circuit breaker (M3-F2.6) — catches BEFORE the generic
        # failure handler. WHY pause instead of the doomed retry loop: the
        # live incident burned 7 pages of 429 retries when ONE daily-cap 429
        # (remaining = 0) meant nothing could succeed until reset. The
        # breaker pauses the WHOLE document (card = 'rate_limited', a PAUSE
        # never error-red): this unit → pending with the 429 recorded (NFR2:
        # nothing dropped), remaining pending units stay pending (no wasted
        # dispatch), done units untouched. A clean RETURN (not a raise) keeps
        # the celery logs readable — the abort effect for sibling runs comes
        # from the status flag + the circuit check at this task's start.
        logger.warning("Daily rate limit — pausing document %s: %s", document_id, exc)
        # The reset timestamp rides in the MESSAGE (recorded on the unit's
        # error text) so the Details panel shows when it resumes — the list
        # payload and spec 04 stay untouched (lead decision).
        execute_query(
            "write",
            "sp_ingestion_circuit_break",
            {
                "p_document_id": document_id,
                "p_version_no": version_no,
                "p_page_number": page_number,
                "p_message": f"429 daily cap — auto-resumes at {exc.reset_at or 'unknown'} ({exc})",
            },
        )
        return "rate_limited_paused"

    except Exception as exc:  # noqa: BLE001 — every failure must hit the checkpoint
        retryable = _is_retryable(exc)
        error_text = f"{type(exc).__name__}: {exc}"
        # Failed attempts cost real time too — pass them to the ledger so
        # seconds_spent is truthful on partial/failed documents (NFR1).
        elapsed_seconds = time.monotonic() - started
        try:
            failure = execute_query(
                "write",
                "sp_ingestion_fail_unit",
                {
                    "p_document_id": document_id,
                    "p_version_no": version_no,
                    "p_page_number": page_number,
                    "p_error": error_text,
                    "p_retryable": retryable,
                    "p_elapsed_seconds": elapsed_seconds,
                },
            )
            unit_status = failure[0]["p_unit_status"] if failure else "failed"
        except Exception as fail_exc:
            # WHY this nested guard: an exception INSIDE the failure handler
            # must not mask the original extraction error — the caller/tester
            # needs to see what actually broke. The unit may stay 'processing'
            # here; the claim's 15-minute lease makes it claimable again —
            # actual recovery still needs a task delivery (M2's retry endpoint
            # or operator re-dispatch), and lease reclaims can push attempts
            # past 3 (recovery ≠ retry; the cap governs failed-status retries).
            logger.error(
                "fail_unit itself failed doc=%s page=%s: %s (original error: %s)",
                document_id, page_number, fail_exc, error_text,
            )
            raise exc
        logger.warning(
            "Page job failed doc=%s page=%s attempt=%s retryable=%s unit=%s: %s",
            document_id, page_number, attempts, retryable, unit_status, error_text,
        )

        if unit_status == "pending":
            # Transient failure with attempts left: the unit went back to
            # 'pending', so the retry re-claims cleanly (attempts+1 there).
            # countdown comes from the schedule; guard against overflow.
            # NOTE: if the worker dies between the fail_unit commit and this
            # retry publish, the pending unit has no queued message — M2's
            # retry endpoint is the designated recovery path for that window.
            countdown = BACKOFF_SCHEDULE[min(attempts, len(BACKOFF_SCHEDULE)) - 1]
            raise self.retry(exc=exc, countdown=countdown)

        # Permanent failure (or retries exhausted): finalize so the document
        # moves to partial/failed once every other page is terminal.
        execute_query(
            "write",
            "sp_ingestion_finalize_document",
            {"p_document_id": document_id, "p_version_no": version_no},
        )
        return "failed"
