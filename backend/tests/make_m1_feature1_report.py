# Builds the M1-feature-1 (upload endpoint) test report workbook per spec 08.
# Run: python backend/tests/make_m1_feature1_report.py  → tests/reports/M1_feature1_report.xlsx

from datetime import datetime, timezone, timedelta

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

IST = timezone(timedelta(hours=5, minutes=30))
RUN_DATE = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
RUN_ID_PREFIX = "M1F1"

HEADERS = ["Run ID", "Date", "Feature", "Scenario", "Input", "Expected", "Actual", "PASS/FAIL", "Evidence"]

ROWS = [
    [
        "T1a", RUN_DATE, "M1 Feature 1 — Upload endpoint",
        "Happy path: upload valid 1-page PDF",
        "POST /api/documents multipart file=backend/tests/fixtures/sample.pdf, source=other",
        '202 {"document_id":1,"status":"queued"}',
        '202 {"document_id":1,"status":"queued"}',
        "PASS",
        "DB: 1 documents row (id=1, status=queued, current_version=1, total_pages=1, file_hash f846446e…d14d == local sha256 of fixture); 1 document_versions row (version_no=1, page_count=1, same hash); 1 ingestion_units row (page unit_key=1, status=pending, attempts=0). Row counts: docs=1, versions=1, units=1.",
    ],
    [
        "T1b", RUN_DATE, "M1 Feature 1 — Upload endpoint",
        "Source field validation (failure path)",
        "POST sample.pdf with source=test, then source=notasource",
        "400 invalid_file (source is enum-validated per spec 04)",
        '400 {"error":{"code":"invalid_file","message":"source must be one of: docvqa, edgar, other, pubtabnet."}} (both values)',
        "PASS",
        "Handler rejects out-of-set source BEFORE touching the DB; no rows created (verified docs count unchanged). Note: assignment brief suggested source=test; the API enforces the spec's allowed set — test brief adjusted, not a code issue.",
    ],
    [
        "T2", RUN_DATE, "M1 Feature 1 — List endpoint",
        "GET /api/documents card fields match DB",
        "GET /api/documents after T1",
        '200 [{"id":1,"filename":"sample.pdf","source":"other","status":"queued","pages_done":0,"pages_total":1,"pages_failed":0,"warning_count":0,...}]',
        '200 [{"id":1,"filename":"sample.pdf","source":"other","status":"queued","pages_done":0,"pages_total":1,"pages_failed":0,"warning_count":0,"tokens_used":0,"seconds_spent":0.0,"created_at":"2026-12-12T08:41:47.564503+00:00"}]',
        "PASS",
        "List numbers derived from ingestion_units per spec FR1; matches DB state (0 done / 1 total / 0 failed units).",
    ],
    [
        "T3a", RUN_DATE, "M1 Feature 1 — Detail endpoint",
        "GET /api/documents/{id} jsonb shape",
        "GET /api/documents/1",
        '200 with pages/tables/warnings as jsonb arrays, figures_count int',
        '200 {"document_id":1,...,"pages":[],"tables":[],"warnings":[],"figures_count":0}',
        "PASS",
        "Empty arrays are correct pre-worker: fn_document_get reads the pages/tables/warnings tables, which the worker fills during processing (ingestion_units are the pending checkpoints).",
    ],
    [
        "T3b", RUN_DATE, "M1 Feature 1 — Detail endpoint",
        "Detail for missing document",
        "GET /api/documents/999999",
        '404 {"error":{"code":"document_not_found",...}}',
        '404 {"error":{"code":"document_not_found","message":"No document with id 999999."}}',
        "PASS",
        "Soft-delete rule verified at fn level: WHERE deleted_at IS NULL yields no row → handler returns 404.",
    ],
    [
        "T4", RUN_DATE, "M1 Feature 1 — Upload endpoint",
        "Non-PDF rejected (failure path)",
        "POST fake.txt.pdf (ASCII text bytes, .pdf name) source=other",
        '400 {"error":{"code":"invalid_file",...}}',
        '400 {"error":{"code":"invalid_file","message":"Only PDF files are accepted."}}',
        "PASS",
        "Rejection is content-based (magic bytes), not extension-based — the .pdf filename did not fool it. No DB rows created.",
    ],
    [
        "T5a", RUN_DATE, "M1 Feature 1 — Duplicate guard",
        "Identical file, renamed → 409, zero processing",
        "POST sample-copy.pdf (byte-identical copy of sample.pdf, different filename) source=edgar",
        '409 {"error":{"code":"duplicate_document",...,"existing_document_id":1}}',
        '409 {"error":{"code":"duplicate_document","message":"This file is already in your library as sample.pdf.","existing_document_id":1}}',
        "PASS",
        "DB after attempt: docs=1, versions=1, units=1 (unchanged) — zero new processing; 409 body names the existing document and its id per spec 04.",
    ],
    [
        "T5b", RUN_DATE, "M1 Feature 1 — Duplicate guard",
        "Concurrent race: two simultaneous uploads of the same fresh file",
        "Two concurrent POSTs (in-process HttpClient tasks, both in flight simultaneously) of backend/tests/fixtures/sample-race.pdf (fresh unique bytes)",
        "Exactly one 202 and one 409; DB gains exactly 1 documents / 1 versions / N units rows",
        "RACE1: 202 {\"document_id\":2,\"status\":\"queued\"} | RACE2: 409 duplicate_document, existing_document_id=2",
        "PASS",
        "DB after race: docs=2, versions=2, units=2 — the race created exactly one document; fn_file_hash_exists + insert race has no hole under concurrency (checked at upload acceptance, DB constraint `UNIQUE (document_id, version_no, unit_type, unit_key)` intact).",
    ],
    [
        "T6", RUN_DATE, "M1 Feature 1 — Error contract",
        "All error bodies follow spec 04: {\"error\":{\"code\",\"message\"}}",
        "Sweep: 400 invalid_file (bad source, non-PDF), 409 duplicate_document, 404 document_not_found",
        'Every handler error body is {"error":{...}} — never {"detail":...}',
        "All four handler error responses match the contract exactly (see T1b/T4/T5a/T3b).",
        "PASS",
        "NOTE (low): framework-level 422 responses for malformed requests (non-integer path id, missing file field) still use FastAPI's default {\"detail\":[...]} shape — these occur before the handler runs. Optional polish: a 422 exception handler for contract purity.",
    ],
]

SUMMARY = [
    ("Run ID prefix", RUN_ID_PREFIX),
    ("Date executed", RUN_DATE),
    ("Feature", "M1 Feature 1 — Upload endpoint + per-page checkpoint units (spec 04, FR1, milestone M1 DoD)"),
    ("Environment", "docker compose stack (postgres/redis/flyway/backend/worker/frontend) at localhost:8000; DB evidence via psql on published port 5433"),
    ("Fixture", "backend/tests/fixtures/sample.pdf — Pillow-rendered single-page PDF (800x1000 image, no text layer → IMAGE-BASED; relevant later for OCR-path tests). Race fixture: sample-race.pdf (unique bytes). Invalid fixture: fake.txt.pdf (text bytes, .pdf name)."),
    ("Checks executed", "9 (T1a, T1b, T2, T3a, T3b, T4, T5a, T5b, T6)"),
    ("PASS", "9"),
    ("FAIL", "0"),
    ("Verdict", "OVERALL PASS — upload endpoint + per-page checkpoint units meet spec 04 / FR1 / M1 DoD for the API layer. Worker processing (units → done, pages/chunks rows) is out of scope for this report (M1 feature 2)."),
    ("Notes for coder", "1) source=test from the assignment brief is not in the API's allowed enum (docvqa/edgar/other/pubtabnet) — tests used source=other; confirm intended. 2) Framework 422s use {\"detail\":...} (see T6 note) — optional 422 handler for full contract purity. 3) Local docker CLI is blocked in the tester sandbox; all evidence via HTTP + psql (:5433)."),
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

for row in ROWS:
    ws.append(row)
    verdict = row[7]
    verdict_cell = ws.cell(row=ws.max_row, column=8)
    verdict_cell.fill = pass_fill if verdict == "PASS" else fail_fill
    verdict_cell.font = Font(bold=True)

widths = [10, 22, 30, 40, 45, 45, 45, 11, 70]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w
for row in ws.iter_rows(min_row=2):
    for cell in row:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
ws.freeze_panes = "A2"

s = wb.create_sheet("Summary")
s.append(["PaperTrail — M1 Feature 1 test report"])
s["A1"].font = Font(bold=True, size=14)
s.append([])
for label, value in SUMMARY:
    s.append([label, value])
    s.cell(row=s.max_row, column=1).font = Font(bold=True)
s.column_dimensions["A"].width = 20
s.column_dimensions["B"].width = 130
for row in s.iter_rows(min_row=4):
    row[1].alignment = Alignment(wrap_text=True, vertical="top")

wb.save("tests/reports/M1_feature1_report.xlsx")
print("saved tests/reports/M1_feature1_report.xlsx")
