# Adds the "M1-feature2-retest" sheet to tests/reports/M1_feature2_report.xlsx with the
# post-fix re-run results (transformers pin + kind fix + float params; V4 embed dim 2048).
# Run: python backend/tests/make_m1_feature2_retest_sheet.py

from datetime import datetime, timezone, timedelta

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

IST = timezone(timedelta(hours=5, minutes=30))
RUN_DATE = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")

HEADERS = ["Run ID", "Date", "Feature", "Scenario", "Input", "Expected", "Actual", "PASS/FAIL", "Evidence"]

ROWS = [
    [
        "RT-1", RUN_DATE, "M1 Feature 2 retest — extraction pipeline",
        "Previous FAILs (F2-2/F2-3/F2-4) after transformers pin 4.57.6 + kind fix + float params + V4 (embed dim 2048): document reaches terminal success",
        "Doc 6 = sample4pages.pdf (fresh 4-page Pillow fixture, sha256 3a0f7580…1431), uploaded 2026-12-12 15:27 IST before the fix deploy; processed after rebuild",
        "document.status='ready'; all units 'done'; seconds_spent > 0",
        "documents: status='ready', seconds_spent=382.4579; ingestion_units: 4/4 status='done' (unit 1 attempts=1, units 2-3 attempts=4, unit 4 attempts=5 — retries across the outage round were re-run per unit, never from scratch)",
        "PASS",
        "F2-2 terminal-status FAIL → PASS; F2-4 lifecycle FAIL → PASS. Bonus evidence: per-unit retry/backoff machinery demonstrably works (attempts 4-5 recorded on units 2-4; completed pages stayed done).",
    ],
    [
        "RT-2", RUN_DATE, "M1 Feature 2 retest — pages evidence",
        "pages rows: done + page_hash + OCR confidence (image-based fixture → OCR ran)",
        "SELECT page_number, status, page_hash, ocr_confidence FROM pages WHERE document_id=6",
        "4 pages status='done', page_hash non-empty, ocr_confidence populated (>0 plausible for OCR)",
        "4 rows: p1 done hash 7963cf9fcf5f13c4… ocr 0.98705; p2 done e1a0329a1a9704bb… 0.97999; p3 done 04d75cc94a32efce… 0.98674; p4 done c9e78583dfa8630b… 0.98957",
        "PASS",
        "OCR ran on all 4 image-based pages with 0.98-0.99 confidence. Independent confirmation of the lead's live verification.",
    ],
    [
        "RT-3", RUN_DATE, "M1 Feature 2 retest — chunks evidence",
        "chunks: non-empty OCR content, kind set, bbox {x,y,w,h}, embedding 2048-dim (F3 landed), tsv populated",
        "SELECT ... FROM chunks WHERE document_id=6 (4 rows, one per page)",
        "content non-empty (may be imperfect OCR), kind in (prose/caption), bbox floats, vector_dims(embedding)=2048, tsv non-null",
        "4 rows, all kind='prose' (one per page); sample (chunk 1, p2): content 'PaperTrail Extraction Re-test- Page 2 Region | Sales| Target North |420000 |4000…' — OCR text matches the drawn fixture text; bbox x=42.0 y=43.67 w=122.0 h=207.33; vector_dims=2048 on ALL 4; tsv non-null on ALL 4",
        "PASS",
        "Embedding dims match EMBED_DIM=2048 (V4 'embed dim 2048' migration applied per flyway_schema_history). Content correctly extracted from pixels — OCR quality high on these fixtures.",
    ],
    [
        "RT-4", RUN_DATE, "M1 Feature 2 retest — tables/cells/figures/warnings",
        "Structured-content rows for doc 6",
        "SELECT counts FROM tables/table_cells/figures/warnings WHERE document_id=6",
        "tables+cells only if Docling detects a real table; figures only if embedded images exist; warnings only where justified",
        "tables=0, table_cells=0, figures=0, warnings=0; API detail shows tables:[] figures_count:0 warnings:[] (consistent)",
        "PASS (with honest caveat)",
        "Page 2's 'table' was text drawn as pixels (no ruled lines/cells), so Docling read it as prose — the tables/cells path was NOT exercised by this fixture and needs a true ruled-table PDF to verify (deferred check, needs new fixture). figures=0 is correct (no embedded images). warnings=0 is justified (no empty/unparseable pages).",
    ],
    [
        "RT-5", RUN_DATE, "M1 Feature 2 retest — API envelope regression",
        "GET /api/documents/6 after extraction",
        "GET /api/documents/6",
        '200 {"status":"success","code":"document_detail","data":{"status":"ready","total_pages":4,...}} with pages array 4× done',
        '200 envelope: data.status="ready", pages:[4×{status:"done",has_warnings:false}], tokens_used=223, seconds_spent=382.4579, figures_count=0, warnings:[]',
        "PASS",
        "Envelope + detail shape intact post-deploy; has_warnings=false per page consistent with DB.",
    ],
    [
        "NOTE-1", RUN_DATE, "M1 Feature 2 retest — debugging story (kept per lead)",
        "Root cause of the previous round's FAILs",
        "Original error (ingestion_units.error, verbatim): RuntimeError: Failed to load image processor from /root/.cache/huggingface/hub/models--docling-project--docling-layout-heron/snapshots/8f39ad3…: Could not import module 'AutoImageProcessor'",
        "Fix: transformers pinned to 4.57.6 (+ kind fix + float params) → AutoImageProcessor imports in-container → extraction works end-to-end",
        "Confirmed fixed: doc 6 processed to ready with full extraction evidence (RT-1..RT-5)",
        "NOTE",
        "Lesson recorded: the CPU-torch wheel swap (commit 8caa0c2) had silently changed the transformers resolution; deterministic failure surfaced only via the per-page checkpoint rows — the checkpoint design made root-causing trivial (error text stored per unit).",
    ],
    [
        "NOTE-2", RUN_DATE, "M1 Feature 2 retest — pending checks",
        "Worker kill-test (forced failure mid-document)",
        "Lead runs it with docker access after this round (per assignment F2-E)",
        "Kill worker mid-doc → partial progress persisted; restart/resume completes only remaining pages",
        "PENDING-LEAD",
        "NOTE",
        "Indirect supporting evidence already exists: attempts=4/5 on units 2-4 show mid-flight crashes were recovered by per-unit retry with completed units untouched. Corrupt-file guard re-verified earlier: 400 invalid_file envelope at upload, zero rows. Deferred: tables/cells verification needs a true ruled-table fixture.",
    ],
]

wb = load_workbook("tests/reports/M1_feature2_report.xlsx")
for stale in ("M1-feature2-retest", "M1-feature2-retest-summary"):
    if stale in wb.sheetnames:
        del wb[stale]
ws = wb.create_sheet("M1-feature2-retest")

ws.append(HEADERS)
for cell in ws[1]:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill(start_color="548235", end_color="548235", fill_type="solid")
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

widths = [10, 22, 34, 42, 46, 46, 46, 11, 68]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[chr(64 + i)].width = w
for row in ws.iter_rows(min_row=2):
    for cell in row:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
ws.freeze_panes = "A2"

s = wb.create_sheet("M1-feature2-retest-summary")
s.append(["PaperTrail — M1 Feature 2 RETEST (post-fix) summary"])
s["A1"].font = Font(bold=True, size=14)
s.append([])
for label, value in [
    ("Date executed", RUN_DATE),
    ("Scope", "Independent re-verification of the 3 previous FAILs (F2-2/F2-3/F2-4) after transformers 4.57.6 pin + kind fix + float params + V4 embed-dim-2048 migration"),
    ("Checks executed", "7 (RT-1..RT-5 PASS; NOTE-1 root-cause story; NOTE-2 pending items)"),
    ("PASS", "5"),
    ("FAIL", "0"),
    ("Verdict", "OVERALL PASS — extraction pipeline works end-to-end: doc 6 'ready', 4/4 units done, pages with OCR confidence 0.98-0.99, 4 prose chunks with 2048-dim embeddings + tsv + bbox, envelope intact. Tables/cells path still needs a ruled-table fixture; kill-test pending with lead."),
    ("Root cause (kept for the record)", "transformers inside the worker image could not import AutoImageProcessor (docling-layout-heron loader) after the CPU-torch wheel swap changed dependency resolution; fixed by pinning transformers==4.57.6. See NOTE-1."),
]:
    s.append([label, value])
    s.cell(row=s.max_row, column=1).font = Font(bold=True)
s.column_dimensions["A"].width = 28
s.column_dimensions["B"].width = 130
for row in s.iter_rows(min_row=4):
    row[1].alignment = Alignment(wrap_text=True, vertical="top")

wb.save("tests/reports/M1_feature2_report.xlsx")
print("added M1-feature2-retest + summary sheets to tests/reports/M1_feature2_report.xlsx")
