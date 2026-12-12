# Builds the M1-feature-2 (Docling per-page extraction + storage) test report workbook per spec 08.
# Run: python backend/tests/make_m1_feature2_report.py → tests/reports/M1_feature2_report.xlsx

from datetime import datetime, timezone, timedelta

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

IST = timezone(timedelta(hours=5, minutes=30))
RUN_DATE = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")

HEADERS = ["Run ID", "Date", "Feature", "Scenario", "Input", "Expected", "Actual", "PASS/FAIL", "Evidence"]

ROWS = [
    [
        "F2-1a", RUN_DATE, "M1 Feature 2 — Extraction pipeline",
        "Upload multi-page PDF → 202 envelope, status=processing",
        "POST /api/documents file=sample3pages.pdf (3-page Pillow PDF, 58,017 bytes, 3 /Type /Page objects) source=other",
        '202 {"status":"success","code":"document_uploaded","data":{"document_id":...,"status":"processing"}}',
        '202 {"status":"success","code":"document_uploaded","data":{"document_id":4,"status":"processing"}}',
        "PASS",
        "DB: documents row id=4 status='processing' within ~1s of upload; storage/<hash>/v1/original.pdf written (dfb230eb…/v1/original.pdf, 58,017 bytes — byte-identical to fixture).",
    ],
    [
        "F2-1b", RUN_DATE, "M1 Feature 2 — Extraction pipeline",
        "Per-page checkpoint units created and claimed by worker",
        "DB ingestion_units for document_id=4 right after upload",
        "3 units (one per page), status pending → processing, attempts=1, started_at set",
        "3 rows (unit_key 1,2,3): status='processing', attempts=1, started_at 2026-12-12T09:18:10Z (worker claimed all 3 within seconds)",
        "PASS",
        "The unit-of-work-per-page checkpointing (spec 05) works: worker discovered process_page and claimed every unit.",
    ],
    [
        "F2-2", RUN_DATE, "M1 Feature 2 — Extraction pipeline",
        "Worker reaches a TERMINAL status (poll every ~15s, 10-min budget for first-run model download)",
        "Poll documents.status + unit statuses for doc 4",
        "units pending → processing → done; document ends 'ready'",
        "units transitioned processing → FAILED at 09:20:01Z (~111s after claim); document status='failed' — terminal reached, never stuck processing",
        "FAIL",
        "Terminal transition mechanics work (no hang), but the terminal state is failure, not success. Root cause in every unit's error column: RuntimeError: Failed to load image processor from /root/.cache/huggingface/hub/models--docling-project--docling-layout-heron/snapshots/8f39ad3…: Could not import module 'AutoImageProcessor'. → transformer/Docking dependency incompatibility INSIDE the worker image (AutoImageProcessor import fails — typically a transformers version too new/old for the installed docling; suspect the CPU-torch wheel swap in commit 8caa0c2 changed dependency resolution). FIX NEEDED FROM CODER: align transformers/docling versions in backend image and rebuild.",
    ],
    [
        "F2-3", RUN_DATE, "M1 Feature 2 — Extraction storage",
        "Extraction evidence rows (pages/chunks/tables/table_cells/figures/warnings)",
        "DB after terminal status, doc 4",
        "pages: status='done', page_hash non-empty, ocr_confidence set (image-based PDF → OCR ran); chunks with content/kind/bbox, embedding NULL, tsv populated; tables markdown + n_rows/n_cols; table_cells column_name/value_text/value_numeric; figures + PNG on disk; warnings only where justified",
        "ALL ZERO: pages=0, chunks=0, tables=0, table_cells=0, figures=0, warnings=0 rows for document_id=4 and 5",
        "FAIL",
        "No extraction occurred — blocked by the same worker dependency crash (F2-2). Nothing to quote; pipeline dies before Docling produces a page result. Re-run this check after the coder fixes the image and rebuilds. Fixtures ready: sample3pages.pdf (page 2 has a table-like layout, page 3 prose) + corrupt.pdf.",
    ],
    [
        "F2-4", RUN_DATE, "M1 Feature 2 — Lifecycle fields",
        "Lifecycle: status ready, units done, attempts=1, seconds_spent > 0",
        "documents + ingestion_units for docs 4 and 5",
        "status='ready'; all units 'done'; attempts=1; seconds_spent > 0",
        "status='failed' (both docs); units 'failed' attempts=1 (attempts accounting CORRECT); seconds_spent=0 (never set on failure path)",
        "FAIL",
        "Blocked by F2-2 root cause — no success path to observe. Two sub-findings for the coder: (1) attempts=1 per unit is correct behavior on first attempt; (2) seconds_spent stays 0 on failed documents — spec NFR1 wants processing time recorded per document; consider recording elapsed time even on failure.",
    ],
    [
        "F2-5a", RUN_DATE, "M1 Feature 2 — Failure path",
        "Corrupt file (valid %PDF-1.4 header + 2048 garbage bytes) → clean rejection, zero processing",
        "POST /api/documents file=corrupt.pdf source=other",
        "400 invalid_file envelope OR unit-level failure; NEVER stuck processing",
        '400 {"status":"error","code":"invalid_file","message":"The PDF could not be opened — it appears to be corrupt."}',
        "PASS",
        "Upload-time content validation catches corruption BEFORE any rows are created (documents count stayed 5 — no row for corrupt.pdf). Fail-fast with a proper error envelope.",
    ],
    [
        "F2-5b", RUN_DATE, "M1 Feature 2 — Failure path",
        "Unit-level failure handling (real worker exception)",
        "Docs 4 and 5: Docling crash mid-processing",
        "ingestion_units.status='failed' with error text; documents.status='partial' or 'failed'; never stuck in processing",
        "All 6 units (2 docs × 3 pages): status='failed', attempts=1, error text stored (full RuntimeError message incl. snapshot path); documents.status='failed'; list endpoint shows pages_failed=3",
        "PASS",
        "The FR1 failure contract holds: failed page marked failed WITH the error; nothing silently lost; status reaches terminal state deterministically (~111s).",
    ],
    [
        "F2-6", RUN_DATE, "M1 Feature 2 — Envelope regression",
        "Responses still follow the unified envelope",
        "GET /api/documents, GET /api/documents/4, upload responses this round",
        '{"status":...,"code":...,"data"/"message"...} everywhere',
        "Upload 202 document_uploaded; list 200 document_list; detail 200 document_detail — all enveloped; corrupt-upload 400 invalid_file enveloped",
        "PASS",
        "Envelope contract survived the worker feature deploy.",
    ],
    [
        "NOTE-1", RUN_DATE, "M1 Feature 2 — Legacy state observation",
        "Documents uploaded BEFORE the worker task existed never process",
        "Docs 1-3 (uploads from feature-1/envelope rounds, status 'queued', units 'pending')",
        "Worker should eventually claim queued units (or they need a retry/requeue path)",
        "Docs 1,2,3 still status='queued' with units 'pending' after ~1h; worker only claims units of NEW uploads",
        "NOTE",
        "Not this feature's bug — jobs enqueued before process_page existed were dropped/never handled. Flagging because the library will show stuck 'queued' cards until M2's retry endpoint (or a manual requeue) lands.",
    ],
]

SUMMARY = [
    ("Run ID prefix", "M1F2"),
    ("Date executed", RUN_DATE),
    ("Feature", "M1 Feature 2 — Docling per-page extraction + storage (spec 05, FR1, spec 03 shapes)"),
    ("Environment", "docker compose stack at localhost:8000; worker claims page units from Redis queue; DB evidence via psql on published port 5433"),
    ("Fixtures", "sample3pages.pdf (3-page Pillow PDF: p1 prose+numbers, p2 table-like layout, p3 prose; IMAGE-BASED → extraction relies on OCR), corrupt.pdf (%PDF-1.4 header + 2048 garbage bytes), sample3pages-v2.pdf (fresh-byte retry probe). All in backend/tests/fixtures/."),
    ("Checks executed", "9 (F2-1a, F2-1b, F2-2, F2-3, F2-4, F2-5a, F2-5b, F2-6, NOTE-1)"),
    ("PASS", "5"),
    ("FAIL", "2 (F2-2, F2-3, F2-4 — same root cause)"),
    ("NOTE", "1 (legacy queued docs)"),
    ("Verdict", "OVERALL FAIL — checkpoint/queue/failure mechanics all work (units claimed, failures recorded with error text, terminal statuses, corrupt-file guard), but the core extraction is BLOCKED by a worker dependency bug: Docling cannot load the docling-layout-heron image processor ('Could not import module AutoImageProcessor'). Deterministic across 2 uploads × 3 pages. No pages/chunks/tables/figures are produced."),
    ("Root cause + fix hint for coder", "Worker error (verbatim, ingestion_units.error): RuntimeError: Failed to load image processor from /root/.cache/huggingface/hub/models--docling-project--docling-layout-heron/snapshots/8f39ad3c0b4c58e9c2d2c84a38465abf757272d8: Could not import module 'AutoImageProcessor'. Are this object's requirements defined correctly? Set the logging verbosity to DEBUG for the original import error. → The transformers version inside the backend/worker image cannot import AutoImageProcessor (import moved/removed in newer transformers, or docling pin mismatch). Check `pip show transformers docling` inside the image, pin compatible versions in backend/requirements.txt (the CPU-torch wheel swap in 8caa0c2 likely altered resolution), rebuild, then re-run checks F2-2/F2-3/F2-4."),
    ("Notes", "Docs 1-3 stuck 'queued' from pre-worker rounds (NOTE-1) — retry/requeue path lands in M2. Local docker CLI blocked in tester sandbox; evidence via HTTP + psql (:5433)."),
]

wb = Workbook()

ws = wb.active
ws.title = "Results"
ws.append(HEADERS)
for cell in ws[1]:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    cell.alignment = Alignment(vertical="center")

pass_fill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
fail_fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
note_fill = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")

for row in ROWS:
    ws.append(row)
    verdict = row[7]
    verdict_cell = ws.cell(row=ws.max_row, column=8)
    verdict_cell.fill = pass_fill if verdict == "PASS" else (note_fill if verdict == "NOTE" else fail_fill)
    verdict_cell.font = Font(bold=True)

widths = [10, 22, 32, 42, 46, 46, 46, 11, 70]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w
for row in ws.iter_rows(min_row=2):
    for cell in row:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
ws.freeze_panes = "A2"

s = wb.create_sheet("Summary")
s.append(["PaperTrail — M1 Feature 2 (Docling per-page extraction + storage) test report"])
s["A1"].font = Font(bold=True, size=14)
s.append([])
for label, value in SUMMARY:
    s.append([label, value])
    s.cell(row=s.max_row, column=1).font = Font(bold=True)
s.column_dimensions["A"].width = 28
s.column_dimensions["B"].width = 130
for row in s.iter_rows(min_row=4):
    row[1].alignment = Alignment(wrap_text=True, vertical="top")

wb.save("tests/reports/M1_feature2_report.xlsx")
print("saved tests/reports/M1_feature2_report.xlsx")
