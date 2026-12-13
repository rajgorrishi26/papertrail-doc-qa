# Builds the M3-feature-2 (table path + router) test report workbook per spec 08.
# Run: python backend/tests/make_m3_feature2_report.py → tests/reports/M3_feature2_report.xlsx

from datetime import datetime, timezone, timedelta

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

IST = timezone(timedelta(hours=5, minutes=30))
RUN_DATE = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")

HEADERS = ["Run ID", "Date", "Feature", "Scenario", "Input", "Expected", "Actual", "PASS/FAIL", "Evidence"]

ROWS = [
    [
        "T1", RUN_DATE, "M3 Feature 2 — Table path",
        "Ingestion of ruled-table PDF → tables + cells structurally stored",
        "POST /api/documents file=ruled_table_2pages.pdf (2 pages: p1 real ruled grid, p2 prose) source=edgar → doc 7, ready in 266s, 2/2 units done attempts=1",
        "tables row: status=parsed, n_rows=4, n_cols=4; table_cells ≥12 incl. header Company/2021/2022/2023 + value_numeric parsed (1200/1450/1700/980/1020/1110/2300/2450/2700)",
        "tables: table_id=1, page_start=1, page_end=1, n_rows=4, n_cols=4, status='parsed', confidence=1.0, markdown contains all 4 rows verbatim (Alpha Corp 1,200/1,450/1,700 · Beta 980/1,020/1,110 · Gamma 2,300/2,450/2,700); table_cells=16 rows; sample cell (row 1,col 2): value_text='1,450', value_numeric=1450.0, page_number=1",
        "PASS",
        "Carried note from two prior rounds ('tables/cells not exercised') CLOSED: the ruled grid was detected and stored structurally with numeric parsing. MINOR GAP: table_cells.column_name is NULL on all 16 cells (header row exists as row 0 value_text, but column identity is not propagated) — see RT-DEFECT.",
    ],
    [
        "T2", RUN_DATE, "M3 Feature 2 — Table path",
        "Table-route question → answer with table citation",
        'POST {"question":"What was Alpha Corp operating expense in 2022?"} (query 11; LLM call 1) + faithful rephrase {"According to the table, what was Alpha Corp value in 2022?"} (query 12; LLM call 2)',
        "meta route=table/both → answer contains 1450 EXACT → citation with table_id → DB citations row with table_id NOT NULL",
        "BOTH queries REFUSED: 'I cannot answer this question from the documents in your library.' q11 meta route='both' but ledger route='text'; q12 route='text'; zero table evidence in either evidence array; citations=[] and DB citations rows=0 with table_id",
        "FAIL",
        "The table path produced NOTHING at runtime across 2 phrasings. Root cause NOT the security layer (see T6 — qa_readonly works and returns the exact row when run as the app user). Prime suspect for coder: table_cells.column_name is NULL everywhere, so any generated SQL filtering on column_name (e.g. WHERE column_name='2022') returns 0 rows → table path yields nothing → falls back to text → refusal. SECONDARY BUG: SSE meta route ('both') ≠ query_logs.route ('text') — the final route decision is not what the user was told.",
    ],
    [
        "T3", RUN_DATE, "M3 Feature 2 — Table path",
        "Comparison across two rows",
        '{"question":"Compare Alpha and Beta operating expenses in 2023"} (query 13; LLM call 3)',
        "Answer contains 1700 vs 1110 with table citations",
        "REFUSED (query 13, refused=true, citations=[], ledger route='text') — same defect signature as T2",
        "FAIL",
        "Comparison is impossible for the model without table-path rows. Will pass once the table path returns cells (data IS in vw_qa_cells — verified via psql).",
    ],
    [
        "T4", RUN_DATE, "M3 Feature 2 — Router integrity",
        "Narrative question → text route with prose evidence",
        '{"question":"What does the appendix say about the figures?"} (query 14; LLM call 4)',
        "route=text, answer from prose, verified citation",
        "route='text' (meta AND ledger — consistent for text path); answer: 'The appendix states that figures are unaudited and rounded to the nearest thousand, and currency conversions use year-end rates [1].'; citations event carries {document_id:6, page_number:4, table_id:null, bbox, verified:true}; DB citations row verified=t",
        "PASS",
        "Text path fully correct with the new document in the corpus; citation has table_id NULL (correct for prose claims).",
    ],
    [
        "T5", RUN_DATE, "M3 Feature 2 — Trap (numeric)",
        "Nonexistent company/year → refusal, no fabricated numbers",
        '{"question":"What was Zeta Corp revenue in 1999?"} (query 15; LLM call 5)',
        "refused=true, no invented figures",
        "meta route='both' → delta refusal 'I cannot answer...' → citations [] → done {refused:true, tokens_in:1104, tokens_out:587, latency_ms:5823}; ledger refused=t",
        "PASS",
        "Trap refused cleanly (no fabricated numbers). Note meta='both' but ledger='text' again — same route-discrepancy bug as T2.",
    ],
    [
        "T6", RUN_DATE, "M3 Feature 2 — Security live-check",
        "qa_readonly runtime proof (reviewer's deferred confirmation)",
        "Simulated the EXACT gateway flow as the app's DB user via psql: BEGIN; SET LOCAL ROLE qa_readonly; SET LOCAL statement_timeout='10s'; SELECT ... FROM vw_qa_cells WHERE table_id=1 AND row_index=1; COMMIT",
        "SET ROLE succeeds for app user; restricted query returns the table row",
        "Full success: SET LOCAL ROLE qa_readonly accepted (papertrail is a member via V6), vw_qa_cells returned row 1 = Alpha Corp | 1,200 | 1,450 | 1,700 with value_numeric parsed; V6 'qa readonly role' applied success=t in flyway_schema_history",
        "PASS",
        "THE REVIEWER'S DEFERRED RUNTIME PROOF IS DONE: SET LOCAL ROLE qa_readonly WORKS for the app user and returns data. A successful T2 was supposed to be this proof; since T2 failed, I proved it directly at the DB layer with the same statements the gateway runs (gateway.py lines 143-145). The T2/T3 failures are therefore NOT a permissions problem — the bug lives in the router/SQL-generation/service layer upstream of the gateway.",
    ],
    [
        "RT-DEFECT", RUN_DATE, "M3 Feature 2 — Defect summary for coder",
        "Table path: 3 candidate root causes, ranked",
        "Evidence: gateway.py raw-select flow read; psql simulations; all 5 ledger rows this round",
        "n/a",
        "1) table_cells.column_name NULL on all 16 cells (worker never propagates header names) → column-keyed generated SQL returns 0 rows. 2) SSE meta route ≠ query_logs.route (q11 meta='both'/ledger='text'; q15 same; q12 router said 'text' even for a question literally mentioning 'the table') → router classification unreliable AND final route not surfaced to the user. 3) No table evidence row type exists in the evidence event (all evidence is prose chunks) — if the table path ran and found nothing, the user cannot distinguish 'no table rows' from 'table path never ran'.",
        "FAIL",
        "Recommended fix order: populate column_name in the worker (from row 0 of the grid) → add a table-evidence shape to the evidence event → make SSE meta route match the final ledger route. Backend logs (docker) will confirm which SQL was generated for q11-13 — capture `docker compose logs backend --tail 200` for queries 11-13; I have no docker access in this sandbox.",
    ],
]

SUMMARY = [
    ("Run ID prefix", "M3F2"),
    ("Date executed", RUN_DATE),
    ("Feature", "M3 Feature 2 — table path + router (spec 06 table retrieval, FR2 router, security role qa_readonly + statement_timeout, V6)"),
    ("Environment", "docker compose stack at localhost:8000; corpus = doc 7 (ruled_table_2pages.pdf, 2 pages) + doc 6; DB evidence via psql :5433; 5 of ~5-8 LLM calls used"),
    ("Fixture result", "ruled_table_2pages.pdf → doc 7 ready in 266s; grid detected as tables row (4x4, parsed, confidence 1.0) + 16 table_cells with value_numeric parsed; carried 'tables/cells not exercised' note CLOSED (T1)"),
    ("Checks executed", "7 (T1, T2, T3, T4, T5, T6, RT-DEFECT)"),
    ("PASS", "3 (T1 ingestion/storage, T4 router-text + refusal-free prose, T5 trap refusal; T6 security proof PASS)"),
    ("FAIL", "2 (T2 table-route answer, T3 comparison — same root cause)"),
    ("Verdict", "OVERALL FAIL WITH MAJOR PROGRESS — structural table storage (ingestion side) works completely; text route and refusal protocol work with the new corpus; qa_readonly security role PROVEN at runtime (direct gateway-flow simulation returned the exact Alpha Corp row). But the table ANSWER path is broken: 3/3 table questions refused with zero table evidence — failures are upstream of the gateway (router/SQL generation), prime suspect NULL table_cells.column_name breaking column-keyed generated SQL."),
    ("Evidence highlights", "T1: table_id=1 4x4 parsed + 16 cells (sample: row 1 col 2 '1,450'/1450.0). T6: BEGIN; SET LOCAL ROLE qa_readonly; SELECT ... vw_qa_cells → Alpha Corp row returned as app user. T2/T3: queries 11-13 all refused, ledger route='text' despite SSE meta 'both' on q11/q15. T4: query 14 answered with verified prose citation (doc 6 p4). T5: query 15 refused=true."),
    ("Next steps for coder", "1) Worker: populate table_cells.column_name from header row. 2) Investigate generated SQL for queries 11-13 via backend logs (docker access needed). 3) Fix SSE meta route vs ledger route mismatch. 4) Add table evidence shape (table_id/n_rows/matched cells) to the evidence event. 5) Re-run T2/T3 (2 LLM calls) after fix."),
]

wb = Workbook()

ws = wb.active
ws.title = "M3-f2-table-path"
ws.append(HEADERS)
for cell in ws[1]:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill(start_color="7030A0", end_color="7030A0", fill_type="solid")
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

widths = [10, 22, 30, 42, 48, 46, 46, 11, 68]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w
for row in ws.iter_rows(min_row=2):
    for cell in row:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
ws.freeze_panes = "A2"

s = wb.create_sheet("Summary")
s.append(["PaperTrail — M3 Feature 2 (table path + router) test report"])
s["A1"].font = Font(bold=True, size=14)
s.append([])
for label, value in SUMMARY:
    s.append([label, value])
    s.cell(row=s.max_row, column=1).font = Font(bold=True)
s.column_dimensions["A"].width = 26
s.column_dimensions["B"].width = 130
for row in s.iter_rows(min_row=4):
    row[1].alignment = Alignment(wrap_text=True, vertical="top")

wb.save("tests/reports/M3_feature2_report.xlsx")
print("saved tests/reports/M3_feature2_report.xlsx (sheet: M3-f2-table-path)")
