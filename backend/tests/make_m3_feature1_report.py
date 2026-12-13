# Builds the M3-feature-1 (ask endpoint / SSE Q&A) test report workbook per spec 08.
# Run: python backend/tests/make_m3_feature1_report.py → tests/reports/M3_feature1_report.xlsx

from datetime import datetime, timezone, timedelta

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

IST = timezone(timedelta(hours=5, minutes=30))
RUN_DATE = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")

HEADERS = ["Run ID", "Date", "Feature", "Scenario", "Input", "Expected", "Actual", "PASS/FAIL", "Evidence"]

ROWS = [
    [
        "Q1a", RUN_DATE, "M3 Feature 1 — Ask endpoint (SSE)",
        "Real question → SSE event ORDER per spec 04",
        'POST /api/queries {"question":"What annual revenue figure is mentioned in the documents?"} (query_id=5)',
        "events in order: meta(route) → evidence(array) → delta*(streaming text) → citations → done",
        "Exact order observed: meta {query_id:5, route:'text'} → evidence [4 chunks w/ doc,page,kind,bbox] → delta ×6 → citations → done {refused:false, tokens_in:419, tokens_out:161, latency_ms:2795}",
        "PASS",
        "Content-Type: text/event-stream; charset=utf-8. Evidence payload carries document_id/doc_filename/page_number/kind/bbox per chunk — provenance present.",
    ],
    [
        "Q1b", RUN_DATE, "M3 Feature 1 — Ask endpoint (SSE)",
        "Answer contains the real figure with [n] citation markers (cross-checked against DB chunks)",
        "Same query; figure cross-check via psql chunks table",
        "Answer streams the true figure 2,345,678 USD with an [n] marker",
        "Streamed deltas assembled: 'The annual revenue figure mentioned in the documents is 2,345,678 USD [1].' — figure matches DB: chunk 3 (doc 6, page 1) contains 'Annual revenue: 2,345,678 USD'",
        "PASS",
        "No hallucinated numbers: the figure in the answer is byte-identical to the OCR-extracted chunk content.",
    ],
    [
        "Q1c", RUN_DATE, "M3 Feature 1 — Ask endpoint (SSE)",
        "Citations event + citations persistence",
        "Same query; SSE citations event + SELECT count(*) FROM citations",
        "citations event lists verified citations; citations rows written per spec FR3 (query_logs + citations written)",
        "citations event = data: [] (EMPTY) although answer text carries [1]; citations table = 0 rows for ALL queries (incl. lead's query 3 with two [1] markers)",
        "FAIL",
        "FOR THE CODER: the verification/citation pipeline emits and persists nothing. The [1] marker is verifiable — it points at evidence chunk 3 (doc 6, p1, bbox present) which contains the exact figure, so it should have been stored in citations (claim/document_id/page_number/bbox/verified) and echoed in the citations event. Alternatively, if the verifier decides a claim is unverifiable it must REPAIR the text (strip [1]). Either way, text-with-markers + empty citations is inconsistent. Only query_logs is written today.",
    ],
    [
        "Q2", RUN_DATE, "M3 Feature 1 — Refusal protocol",
        "Trap question → refused=true, refusal message, zero fabricated facts",
        'POST /api/queries {"question":"Who is the CEO of Mars and what do they eat for breakfast?"} (query_id=6)',
        "done.refused=true; refusal message streamed; no invented facts",
        "meta {query_id:6, route:'text'} → evidence [4 chunks] → delta 'I cannot answer this question from the documents in your library.' → citations [] → done {refused:true, tokens_in:427, tokens_out:275, latency_ms:3191}",
        "PASS",
        "Refusal contains no fabricated facts; DB ledger row 6: refused=true. (Lead's own trap, query 4, also refused=true — consistent.)",
    ],
    [
        "Q3a", RUN_DATE, "M3 Feature 1 — Error net",
        "Unknown API path",
        "GET /api/nonexistent",
        '404 {"status":"error","code":"not_found",...}',
        '404 {"status":"error","code":"not_found","message":"Not Found"}',
        "PASS",
        "Global 404 envelope intact after queries router added.",
    ],
    [
        "Q3b", RUN_DATE, "M3 Feature 1 — Error net",
        "Unknown query id",
        "GET /api/queries/999999",
        '404 {"status":"error","code":"query_not_found",...}',
        '404 {"status":"error","code":"query_not_found","message":"No query with id 999999."}',
        "PASS",
        "Operation-specific code, envelope-compliant.",
    ],
    [
        "Q4a", RUN_DATE, "M3 Feature 1 — History",
        "GET /api/queries recent list",
        "GET /api/queries (4 logged queries)",
        "200 envelope query_list, newest first, ledger fields present",
        '200 {"status":"success","code":"query_list","data":[{query_log_id:6 …refused:true},{5 …refused:false},{4},{3}]} — fields query_log_id/question/route/refused/tokens_in/tokens_out/latency_ms/created_at',
        "PASS",
        "Newest-first ordering; refused flags visible in list.",
    ],
    [
        "Q4b", RUN_DATE, "M3 Feature 1 — History",
        "GET /api/queries/{id} stored answer + route + tokens",
        "GET /api/queries/5",
        "200 envelope query_detail with stored answer, route, tokens",
        '200 {"status":"success","code":"query_detail","data":{"query_log_id":5,"answer":"The annual revenue figure mentioned in the documents is 2,345,678 USD [1].","route":"text","tokens_in":419,"tokens_out":161,"latency_ms":2795,"refused":false}}',
        "PASS",
        "Stored answer matches the streamed answer exactly (round-trip consistency).",
    ],
    [
        "Q5", RUN_DATE, "M3 Feature 1 — DB ledger",
        "query_logs rows: route, tokens, latency, refused flags",
        "SELECT query_log_id, question, route, refused, tokens_in, tokens_out, latency_ms FROM query_logs",
        "route='text', tokens_in/out > 0, latency_ms > 0, refused correct per query (false for real, true for trap)",
        "q5: text, 419/161, 2795ms, refused=f; q6: text, 427/275, 3191ms, refused=t; q3 (lead): text, 425/269, 4649ms refused=f; q4 (lead): text, 425/222, 3191ms refused=t",
        "PASS (1 sub-FAIL)",
        "query_logs fully correct. SUB-FAIL: citations table 0 rows (spec FR3 requires query_logs + citations written) — tracked as Q1c FAIL for the coder.",
    ],
    [
        "Q6", RUN_DATE, "M3 Feature 1 — Envelope",
        "Envelope on JSON endpoints; SSE raw (per spec 04, streams not enveloped)",
        "All queries-router responses this round",
        'JSON: {"status":...,"code":...,"data"/"message"...}; SSE: raw event:/data: lines',
        "query_detail/query_list/not_found/query_not_found all enveloped; SSE body = raw text/event-stream with event:/data: lines, no envelope wrapper",
        "PASS",
        "Mixed-content contract respected exactly as specified.",
    ],
]

SUMMARY = [
    ("Run ID prefix", "M3F1"),
    ("Date executed", RUN_DATE),
    ("Feature", "M3 Feature 1 — Ask endpoint: SSE streaming Q&A with citations + refusal protocol (spec 04 SSE contract, spec 06, FR3 refusal)"),
    ("Environment", "docker compose stack at localhost:8000; corpus = doc 6 (sample4pages.pdf, 4 image-based pages, OCR text, 4 prose chunks w/ 2048-dim embeddings); DB evidence via psql :5433"),
    ("Checks executed", "10 (Q1a, Q1b, Q1c, Q2, Q3a, Q3b, Q4a, Q4b, Q5, Q6)"),
    ("PASS", "8"),
    ("FAIL", "1 (Q1c — citations not persisted/emitted)"),
    ("Verdict", "OVERALL PASS WITH 1 DEFECT — SSE contract, streaming order, refusal protocol, history, ledger fields and envelope all correct; the single defect is that citations are never written to the citations table nor echoed in the citations event even when the answer carries verifiable [1] markers."),
    ("FAIL details for coder", "Q1c: answer text '…2,345,678 USD [1].' (query 5; same for query 3 with two [1]s) + citations SSE event data:[] + SELECT count(*) FROM citations → 0. The [1] is verifiable (evidence chunk 3, doc 6, page 1, bbox present, contains the exact figure). Fix: either (a) persist verified citations (citations.query_log_id/claim/document_id/page_number/bbox/verified) and emit them in the citations event, or (b) if the verifier rejects the claim, strip the [n] marker from the streamed text. Current state is the inconsistent middle."),
    ("Notes", "Corpus only contains prose chunks (no tables/figures) — table-route router classification not exercised this round; needs a ruled-table fixture. Trap refusal correctly produces zero citations (empty citations event is CORRECT for refusals). Local docker CLI blocked in tester sandbox; evidence via HTTP + psql (:5433)."),
]

wb = Workbook()

ws = wb.active
ws.title = "M3-f1-ask-endpoint"
ws.append(HEADERS)
for cell in ws[1]:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill(start_color="2E75B6", end_color="2E75B6", fill_type="solid")
    cell.alignment = Alignment(vertical="center")

pass_fill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
fail_fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
note_fill = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")

for row in ROWS:
    ws.append(row)
    verdict = row[7]
    verdict_cell = ws.cell(row=ws.max_row, column=8)
    verdict_cell.fill = pass_fill if verdict == "PASS" else (note_fill if verdict.startswith("PASS (") else (note_fill if verdict == "NOTE" else fail_fill))
    verdict_cell.font = Font(bold=True)

widths = [10, 22, 32, 42, 46, 46, 46, 11, 68]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w
for row in ws.iter_rows(min_row=2):
    for cell in row:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
ws.freeze_panes = "A2"

s = wb.create_sheet("Summary")
s.append(["PaperTrail — M3 Feature 1 (ask endpoint / SSE Q&A) test report"])
s["A1"].font = Font(bold=True, size=14)
s.append([])
for label, value in SUMMARY:
    s.append([label, value])
    s.cell(row=s.max_row, column=1).font = Font(bold=True)
s.column_dimensions["A"].width = 26
s.column_dimensions["B"].width = 130
for row in s.iter_rows(min_row=4):
    row[1].alignment = Alignment(wrap_text=True, vertical="top")

wb.save("tests/reports/M3_feature1_report.xlsx")
print("saved tests/reports/M3_feature1_report.xlsx (sheet: M3-f1-ask-endpoint)")
