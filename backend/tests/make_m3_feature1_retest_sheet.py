# Adds the "M3-f1-retest" sheet to tests/reports/M3_feature1_report.xlsx with the
# post-fix re-run results (marker filter + no-docs refusal + stream error nets +
# marker neutralization + citations persistence/emission).
# Run: python backend/tests/make_m3_feature1_retest_sheet.py

from datetime import datetime, timezone, timedelta

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

IST = timezone(timedelta(hours=5, minutes=30))
RUN_DATE = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")

HEADERS = ["Run ID", "Date", "Feature", "Scenario", "Input", "Expected", "Actual", "PASS/FAIL", "Evidence"]

ROWS = [
    [
        "RT-A", RUN_DATE, "M3-F1 retest — ask endpoint",
        "Real question: SSE order, clean [1] marker, citations event carries the citation",
        'POST /api/queries {"question":"What annual revenue figure is mentioned in the documents?"} (query_id=7; LLM call 1/4 budget)',
        "meta → evidence → delta* → citations → done; answer contains 2,345,678 USD with clean [1]; citations event lists {document_id, page_number, bbox, verified:true}",
        "Order exact: meta {query_id:7, route:'text'} → evidence [4 chunks w/ provenance] → delta ×4 → citations [{document_id:6, page_number:1, bbox:{x:42.33,y:43.33,w:121.33,h:10.33}, verified:true}] → done {refused:false, tokens_in:431, tokens_out:154, latency_ms:3554}",
        "PASS",
        "Deltas '2,34'+'5,67'+'8 USD [1'+']' join to '2,345,678 USD [1]' — [1] renders CLEAN (no [1[] corruption despite the marker splitting across chunks, which was the old bug's trigger). Previous Q1c FAIL fixed.",
    ],
    [
        "RT-A-db", RUN_DATE, "M3-F1 retest — citations persistence",
        "DB: citations row written with verified=true",
        "SELECT * FROM citations; SELECT answer, refused FROM query_logs WHERE query_log_id=7",
        "≥1 citations row with verified=true, query_log_id matching",
        "citation_id=1, query_log_id=7, claim='2,345,678 USD [1]', document_id=6, page_number=1, verified=t; query_logs row 7: answer='2,345,678 USD [1]', refused=f, tokens 431/154, latency 3554ms",
        "PASS",
        "query_logs + citations both written per spec FR3; claim matches the streamed answer.",
    ],
    [
        "RT-B", RUN_DATE, "M3-F1 retest — trap refusal",
        "Trap → refused=true, citations [], clean refusal (LLM call 2/4 budget)",
        '{"question":"Who is the CEO of Mars and what do they eat for breakfast?"} (query_id=8)',
        "done.refused=true; citations []; refusal message; no fabricated facts",
        "meta {query_id:8, route:'text'} → evidence [4 chunks] → delta 'I cannot answer this question from the documents in your library.' → citations [] → done {refused:true, tokens_in:16, tokens_out:0, latency_ms:3198}",
        "PASS",
        "Regression-safe. Bonus: tokens_out=0 — the refusal now short-circuits before answer generation (was 275 tokens_out pre-fix), saving free-tier budget.",
    ],
    [
        "RT-C", RUN_DATE, "M3-F1 retest — empty-library refusal",
        "No-docs path (new edge)",
        "SKIPPED live per lead instruction — exercising it would require deleting all documents (disruptive to the shared corpus)",
        "Code-path existence confirmed at review level: refusal machinery already proven twice (RT-B trap refusal; query 4 from the lead's smoke round) — the no-documents branch is the same refusal protocol with zero evidence",
        "SKIPPED (live) — deferred to code review / future round after a fresh-corpus reset",
        "SKIPPED",
        "Not testable without deleting shared corpus rows; lead agreed skip is acceptable.",
    ],
    [
        "RT-D", RUN_DATE, "M3-F1 retest — validation envelope",
        "Malformed request → 422 envelope with trimmed details",
        'POST /api/queries with body {} (no question field)',
        '422 {"status":"error","code":"validation_error","details":{"fields":[{"loc","msg","type"}]}} — no ctx/url noise',
        '422 {"status":"error","code":"validation_error","message":"The request failed validation.","details":{"fields":[{"loc":["body","question"],"msg":"Field required","type":"missing"}]}}',
        "PASS",
        "details.fields trimmed to exactly loc/msg/type — the marker-neutralization fix also covers the 422 shape.",
    ],
    [
        "RT-E", RUN_DATE, "M3-F1 retest — error-net sweep",
        "404 unknown path; 405 wrong method; 404 unknown query id — all envelope-shaped",
        "GET /api/nonexistent; DELETE /api/queries; GET /api/queries/999999",
        "not_found 404; http_error 405; query_not_found 404 — all {'status':'error',...}",
        '404 {"status":"error","code":"not_found","message":"Not Found"}; 405 {"status":"error","code":"http_error","message":"Method Not Allowed"}; 404 {"status":"error","code":"query_not_found","message":"No query with id 999999."}',
        "PASS",
        "Stream error nets + route error nets all envelope-compliant.",
    ],
    [
        "RT-F", RUN_DATE, "M3-F1 retest — cleanliness sweep",
        "No duplicated fragments / [1[] corruption / [[INSUFFICIENT_EVIDENCE]] leaks",
        "Join deltas of both streams this round; scan all query_logs.answer and citations.claim rows",
        "Zero occurrences of '[1[]' or 'INSUFFICIENT_EVIDENCE' in streams and ledger",
        "T-A joined: '2,345,678 USD [1]' — clean; T-B refusal clean; DB scan: leak_rows=0, leak_citations=0",
        "PASS",
        "The marker-split corruption signature does not reproduce with the filter deployed.",
    ],
    [
        "NOTE-1", RUN_DATE, "M3-F1 retest — budget",
        "Free-tier OpenRouter budget discipline",
        "Lead budget: ~4-6 calls max this round",
        "Stay within budget",
        "2 LLM calls used (query 7 real, query 8 trap — trap consumed 0 answer tokens); error/validation/sweep checks cost zero LLM calls",
        "NOTE",
        "Half the budget consumed; further rounds this session should stay validation-only or get a fresh cap.",
    ],
]

wb = load_workbook("tests/reports/M3_feature1_report.xlsx")
for stale in ("M3-f1-retest", "M3-f1-retest-summary"):
    if stale in wb.sheetnames:
        del wb[stale]
ws = wb.create_sheet("M3-f1-retest")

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
    verdict_cell.fill = pass_fill if verdict == "PASS" else (note_fill if verdict in ("NOTE", "SKIPPED") else fail_fill)
    verdict_cell.font = Font(bold=True)

widths = [10, 22, 30, 42, 46, 46, 46, 11, 68]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w
for row in ws.iter_rows(min_row=2):
    for cell in row:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
ws.freeze_panes = "A2"

s = wb.create_sheet("M3-f1-retest-summary")
s.append(["PaperTrail — M3 Feature 1 RETEST (post-fix) summary"])
s["A1"].font = Font(bold=True, size=14)
s.append([])
for label, value in [
    ("Date executed", RUN_DATE),
    ("Scope", "Re-test of the previous round's FAIL (Q1c citations) + new fixes: marker filter, marker neutralization, stream error nets, citations persistence/emission, no-docs refusal"),
    ("Checks executed", "8 (RT-A, RT-A-db, RT-B, RT-C skipped, RT-D, RT-E, RT-F, NOTE-1)"),
    ("PASS", "6"),
    ("FAIL", "0"),
    ("SKIPPED", "1 (RT-C empty-library live test — needs corpus deletion; refusal machinery proven via RT-B and lead's query 4)"),
    ("Verdict", "OVERALL PASS — the Q1c defect is FIXED: verified citations now persist (citations row verified=t for query 7) AND the citations SSE event carries document_id/page_number/bbox/verified. Markers render clean even when split across delta chunks ([1[] corruption gone). 422 details trimmed. No INSUFFICIENT_EVIDENCE leaks in stream or ledger."),
    ("Budget", "2 of ~4-6 free OpenRouter calls used (real question + trap; trap cost 0 answer tokens after the short-circuit fix)."),
]:
    s.append([label, value])
    s.cell(row=s.max_row, column=1).font = Font(bold=True)
s.column_dimensions["A"].width = 22
s.column_dimensions["B"].width = 130
for row in s.iter_rows(min_row=4):
    row[1].alignment = Alignment(wrap_text=True, vertical="top")

wb.save("tests/reports/M3_feature1_report.xlsx")
print("added M3-f1-retest + summary sheets to tests/reports/M3_feature1_report.xlsx")
