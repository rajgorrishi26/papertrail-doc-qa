# Builds the M1-refactor (unified response envelope) test report workbook per spec 08.
# Run: python backend/tests/make_m1_refactor_envelope_report.py
#   → tests/reports/M1_refactor_envelope_report.xlsx

from datetime import datetime, timezone, timedelta

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

IST = timezone(timedelta(hours=5, minutes=30))
RUN_DATE = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")

HEADERS = ["Run ID", "Date", "Feature", "Scenario", "Input", "Expected", "Actual", "PASS/FAIL", "Evidence"]

ROWS = [
    [
        "E1", RUN_DATE, "M1 refactor — Unified response envelope",
        "Fresh upload → 202 success envelope",
        "POST /api/documents multipart file=backend/tests/fixtures/sample2.pdf (fresh bytes, sha256 601171…3340), source=other",
        '202 {"status":"success","code":"document_uploaded","data":{"document_id":...,"status":"queued"}}',
        '202 {"status":"success","code":"document_uploaded","data":{"document_id":3,"status":"queued"}}',
        "PASS",
        "DB: documents row id=3 (status=queued, current_version=1, file_hash 6011714686…1b3340 == local sha256 of sample2.pdf); document_versions (version_no=1, page_count=1); ingestion_units (page unit_key=1, status=pending, attempts=0). Docs table now 3 rows (ids 1-3), versions 3, units 3 — prior fixtures intact.",
    ],
    [
        "E2", RUN_DATE, "M1 refactor — Unified response envelope",
        "GET /api/documents → success envelope with array inside data",
        "GET /api/documents (3 documents in DB)",
        '200 {"status":"success","code":"document_list","data":[...]}',
        '200 {"status":"success","code":"document_list","data":[{id:3 sample2.pdf},{id:2 sample-race.pdf},{id:1 sample.pdf}]}, newest first, card fields intact (pages_done/pages_total/pages_failed/warning_count)',
        "PASS",
        "Array lives inside data; envelope fields exactly status/code/data; card schema unchanged from feature-1 round.",
    ],
    [
        "E3a", RUN_DATE, "M1 refactor — Unified response envelope",
        "Detail of fresh document → success envelope",
        "GET /api/documents/3",
        '200 {"status":"success","code":"document_detail","data":{...}}',
        '200 {"status":"success","code":"document_detail","data":{"document_id":3,"filename":"sample2.pdf",...,"pages":[],"tables":[],"warnings":[],"figures_count":0}}',
        "PASS",
        "Payload shape inside data identical to pre-refactor round (jsonb arrays + figures_count).",
    ],
    [
        "E3b", RUN_DATE, "M1 refactor — Unified response envelope",
        "Missing document → error envelope, HTTP status unchanged",
        "GET /api/documents/999999",
        '404 {"status":"error","code":"document_not_found",...}',
        '404 {"status":"error","code":"document_not_found","message":"No document with id 999999."}',
        "PASS",
        "Old shape was {'error':{'code','message'}} — now envelope; HTTP status still 404.",
    ],
    [
        "E4", RUN_DATE, "M1 refactor — Unified response envelope",
        "Non-PDF upload → 400 error envelope",
        "POST fake.txt.pdf (text bytes, .pdf name) source=other",
        '400 {"status":"error","code":"invalid_file",...}',
        '400 {"status":"error","code":"invalid_file","message":"Only PDF files are accepted."}',
        "PASS",
        "Content-based rejection still works; envelope replaces the old {'error':{...}} shape.",
    ],
    [
        "E5", RUN_DATE, "M1 refactor — Unified response envelope",
        "Duplicate re-upload → 409 envelope with details object",
        "POST sample-copy.pdf (byte-identical to sample.pdf from round 1) source=edgar",
        '409 {"status":"error","code":"duplicate_document",...,"details":{"existing_document_id":...,"existing_filename":...}}',
        '409 {"status":"error","code":"duplicate_document","message":"This file is already in your library as sample.pdf.","details":{"existing_document_id":1,"existing_filename":"sample.pdf"}}',
        "PASS",
        "details carries BOTH existing_document_id and existing_filename; HTTP status still 409.",
    ],
    [
        "E6", RUN_DATE, "M1 refactor — Unified response envelope",
        "Unknown route → 404 envelope (was {'detail':'Not Found'})",
        "GET /api/nonexistent",
        '404 {"status":"error","code":"not_found",...}',
        '404 {"status":"error","code":"not_found","message":"Not Found"}',
        "PASS",
        "Global 404 handler now envelopes framework 404s too.",
    ],
    [
        "E7", RUN_DATE, "M1 refactor — Unified response envelope",
        "Health → success envelope with overall",
        "GET /api/health",
        '200 {"status":"success","code":"health_check","data":{"db":"ok","redis":"ok","overall":"ok"}}',
        '200 {"status":"success","code":"health_check","data":{"db":"ok","redis":"ok","overall":"ok"}}',
        "PASS",
        "Byte-identical to the expected contract; health still proves DB function + Redis ping through the gateway.",
    ],
    [
        "E8", RUN_DATE, "M1 refactor — Unified response envelope",
        "Malformed request (missing file field) → 422 envelope (was FastAPI {'detail':[...]})",
        "POST /api/documents with only source form field, no file",
        '422 {"status":"error","code":"validation_error",...}',
        '422 {"status":"error","code":"validation_error","message":"The request failed validation.","details":{"fields":[{"loc":["body","file"],"msg":"Field required","type":"missing"}]}}',
        "PASS",
        "Framework 422s now envelope too — the contract-purity gap flagged in the feature-1 round is closed.",
    ],
    [
        "E9a", RUN_DATE, "M1 refactor — Unified response envelope",
        "Error-shape sweep: every probed edge uses the envelope",
        "Sweep probes: 422 non-integer path id; 405 wrong method (DELETE /api/documents); 400 bad source enum",
        "All responses {'status':'error','code':...} — no {'error':{...}} and no {'detail':...} anywhere",
        "422 → validation_error envelope (details.fields[].loc/type); 405 → {'status':'error','code':'http_error','message':'Method Not Allowed'}; 400 → invalid_file envelope",
        "PASS",
        "12 distinct response bodies observed this round (202, 200×3, 400×2, 404×2, 405, 409, 422×2) — ZERO old-shape remnants. Note: 405 uses generic code 'http_error' — acceptable under the contract; could be specialized later.",
    ],
    [
        "E9b", RUN_DATE, "M1 refactor — Unified response envelope",
        "HTTP status codes unchanged by refactor",
        "Compare against feature-1 round: 202 upload, 200 list/detail/health, 400 invalid, 404 missing doc + missing route, 409 duplicate, 422 malformed",
        "Identical HTTP statuses to pre-refactor behavior",
        "202/200/400/404/409/422 all identical to round 1; only bodies changed",
        "PASS",
        "Contract migration is body-only, as spec 04 requires ('HTTP status codes unchanged').",
    ],
]

SUMMARY = [
    ("Run ID prefix", "M1ENV"),
    ("Date executed", RUN_DATE),
    ("Feature", "M1 refactor — unified response envelope per spec 04: {'status':'success','code':<operation>,'data':...} | {'status':'error','code':...,'message':...,'details':...}"),
    ("Environment", "docker compose stack at localhost:8000 (rebuilt with envelope deploy); DB evidence via psql on published port 5433"),
    ("Fixtures", "sample2.pdf — fresh Pillow-rendered image-based PDF (unique sha256 601171…3340); sample-copy.pdf duplicate probe; fake.txt.pdf non-PDF probe (all in backend/tests/fixtures/)"),
    ("Checks executed", "11 (E1, E2, E3a, E3b, E4, E5, E6, E7, E8, E9a, E9b)"),
    ("PASS", "11"),
    ("FAIL", "0"),
    ("Verdict", "OVERALL PASS — every observed response (success and error, handler and framework-level) uses the unified envelope; HTTP statuses unchanged; no {'error':{...}} or {'detail':...} remnants."),
    ("Notes for coder", "1) 405 responses use generic code 'http_error' (envelope-compliant; optional to specialize per-method). 2) DB rows from previous rounds (docs 1-2) remained intact and consistent — envelope refactor touched API shapes only. 3) Previous-round note resolved: framework 422s are now enveloped (E8). 4) Local docker CLI remains blocked in the tester sandbox; evidence via HTTP + psql (:5433)."),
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

widths = [10, 22, 34, 42, 46, 46, 46, 11, 68]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w
for row in ws.iter_rows(min_row=2):
    for cell in row:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
ws.freeze_panes = "A2"

s = wb.create_sheet("Summary")
s.append(["PaperTrail — M1 refactor (unified response envelope) test report"])
s["A1"].font = Font(bold=True, size=14)
s.append([])
for label, value in SUMMARY:
    s.append([label, value])
    s.cell(row=s.max_row, column=1).font = Font(bold=True)
s.column_dimensions["A"].width = 20
s.column_dimensions["B"].width = 130
for row in s.iter_rows(min_row=4):
    row[1].alignment = Alignment(wrap_text=True, vertical="top")

wb.save("tests/reports/M1_refactor_envelope_report.xlsx")
print("saved tests/reports/M1_refactor_envelope_report.xlsx")
