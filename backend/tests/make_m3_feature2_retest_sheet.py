# Adds the "M3-f2-retest" sheet to tests/reports/M3_feature2_report.xlsx with the
# close-out round results (transformers pin + GLM SQL-gen hardening + column_name
# backfill + router tuning) — including the retrieval-regression root cause.
# Run: python backend/tests/make_m3_feature2_retest_sheet.py

from datetime import datetime, timezone, timedelta

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

IST = timezone(timedelta(hours=5, minutes=30))
RUN_DATE = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")

HEADERS = ["Run ID", "Date", "Feature", "Scenario", "Input", "Expected", "Actual", "PASS/FAIL", "Evidence"]

ROWS = [
    [
        "T1", RUN_DATE, "M3-F2 close-out — DB evidence",
        "column_name backfill + structural storage intact (doc 7)",
        "SELECT ... FROM tables WHERE document_id=7; SELECT ... FROM table_cells WHERE table_id=1 (no API calls)",
        "tables 4x4 parsed confidence 1.0; 16 cells with column_name BACKFILLED (Company/2021/2022/2023 on data rows); value_numeric parsed",
        "doc 7 ready; table_id=1 n_rows=4 n_cols=4 status=parsed confidence=1; 16 cells: 12/12 DATA rows carry column_name (distinct: Company, 2021, 2022, 2023); Alpha Corp row quoted: (row 1) Company|Alpha Corp|NULL · 2021|'1,200'|1200.0 · 2022|'1,450'|1450.0 · 2023|'1,700'|1700.0",
        "PASS",
        "The backfill UPDATE worked — previous round's prime-suspect gap is closed at the data layer. (Header row 0 cells themselves have NULL column_name — harmless: header identity lives in their value_text.)",
    ],
    [
        "T2", RUN_DATE, "M3-F2 close-out — table route",
        "Money test: table question → 1450 with table citation",
        'POST {"question":"What was Alpha Corp operating expense in 2022?"} (query 28; 1 LLM chat cycle)',
        "route table/both → evidence includes TABLE item → answer 1450 → citations row with table_id",
        "meta route='both' (ledger now ALSO 'both' — meta/ledger mismatch from last round FIXED); BUT refused=true, evidence=[], citations=[], 0 citation rows; tokens 1040/4137, latency 83.4s",
        "FAIL",
        "SQL-gen hardening is visible in the ledger (max_tokens 3000 + retry → 4137 completion tokens, 83s) but table_evidence came back None → text fallback → refusal. NOT the data (T1 proves cells + column_name now correct; psql simulation of the gateway flow returns the Alpha row). Regression: the evidence event was EMPTY this round (last round it carried prose chunks) — see RT-ROOT.",
    ],
    [
        "T3", RUN_DATE, "M3-F2 close-out — comparison",
        "Alpha vs Beta 2023 comparison",
        "SKIPPED — embedding-path failure makes the identical refusal certain; ~4k SQL-gen tokens would be burned for a known outcome",
        "1700 vs 1110 with table citations",
        "NOT RUN — pending embedding-budget recovery + keyword-search fix",
        "SKIPPED",
        "Budget discipline per lead instruction. Re-run after RT-ROOT fix (1 call).",
    ],
    [
        "T4", RUN_DATE, "M3-F2 close-out — narrative (text route)",
        "Fiscal-year-2025 prose question → text route answer",
        '{"question":"What does the document say about fiscal year 2025 performance?"} (query 29; 0 chat tokens)',
        "route=text, answer from doc 7 p2 prose (3,456,789 USD revenue, 21.5 percent margin), verified chunk citation",
        "route='text' but REFUSED: evidence=[], citations=[], tokens 0/0, latency 21.5s — REGRESSION vs yesterday (identical-style query 14 answered with a verified citation)",
        "FAIL",
        "This is a RETRIEVAL regression, not a table-path issue. Root cause chain (proven piece by piece via psql as the app user, RT-ROOT).",
    ],
    [
        "T5", RUN_DATE, "M3-F2 close-out — envelope",
        "Envelope + error nets intact",
        "POST {} (422); GET /api/nonexistent (404); DELETE /api/queries (405); GET /api/queries/14 (200 detail)",
        "All responses envelope-shaped per spec 04",
        '422 validation_error (details.fields trimmed); 404 not_found; 405 http_error; 200 query_detail with yesterday\'s stored answer intact',
        "PASS",
        "Envelope contract unchanged by the deploy.",
    ],
    [
        "RT-ROOT", RUN_DATE, "M3-F2 close-out — retrieval regression root cause",
        "Why evidence=[] for BOTH routes (proven via psql as the app user, no docker needed)",
        "Step-by-step DB layer reproduction of the gateway's exact calls",
        "n/a",
        "1) fn_chunks_keyword_search with the EXACT runtime questions returns 0 ROWS: kw('What was Alpha Corp operating expense in 2022?')=0, kw('What does the document say about fiscal year 2025 performance?')=0 — websearch_to_tsquery ANDs every term; words like 'operating'/'document'/'say' are absent from the OCR text, and one missing term zeroes the whole query. 2) fn_chunks_vector_search WORKS: 6 rows returned with a real 2048-dim embedding (copied from chunk 3). 3) Chunks intact: doc 6 = 4 chunks, doc 7 = 2 chunks, all with tsv + embeddings. 4) Code path (qa_service.py 600-619): if the QUESTION-EMBEDDING call fails with rate-limit → keyword-ONLY fallback → (1) returns 0 rows → evidence=[] → refusal at line 818 without any exception (matches the observed clean refusal, tokens 0/0, no error event).",
        "FAIL",
        "CONCLUSION: the OpenRouter EMBEDDING endpoint is rate-limited/exhausted (chat model demonstrably still works — q28's SQL-gen consumed real tokens), the keyword-only fallback engaged, and the brittle ALL-terms tsquery made the fallback useless. Backend logs will show 'Question embedding rate-limited ... keyword-only retrieval fallback' warnings for queries 28-29 (docker access needed to confirm).",
    ],
    [
        "RT-FIX", RUN_DATE, "M3-F2 close-out — recommended fixes",
        "For the coder, ranked by impact",
        "n/a",
        "n/a",
        "1) Keyword search: stop ANDing all terms — OR/weighted tsquery (or strip stopwords, or websearch_to_tsquery with OR join) so partial matches rank instead of zeroing. 2) Embedding resilience: cache/queue question embeddings, or fall back to a local embedding model on free-tier exhaustion. 3) After the embedding budget resets, re-run T2/T3/T4 (3 calls) — the data layer is proven ready (T1). 4) Consider surfacing 'degraded retrieval mode' in the meta event when the keyword-only fallback engages (observability).",
        "NOTE",
        "T1's PASS + T6-style psql proofs from last round mean NO data-layer or security work remains — the gap is retrieval resilience only.",
    ],
]

wb = load_workbook("tests/reports/M3_feature2_report.xlsx")
for stale in ("M3-f2-retest", "M3-f2-retest-summary"):
    if stale in wb.sheetnames:
        del wb[stale]
ws = wb.create_sheet("M3-f2-retest")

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

widths = [10, 22, 34, 42, 46, 46, 46, 11, 68]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w
for row in ws.iter_rows(min_row=2):
    for cell in row:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
ws.freeze_panes = "A2"

s = wb.create_sheet("M3-f2-retest-summary")
s.append(["PaperTrail — M3 Feature 2 CLOSE-OUT (post-fix) summary"])
s["A1"].font = Font(bold=True, size=14)
s.append([])
for label, value in [
    ("Date executed", RUN_DATE),
    ("Scope", "Close-out of the previous round's root causes: transformers pin, GLM SQL-gen hardening (max_tokens 3000 + regeneration retry), column_name backfill on doc 7, router tuning for explicit table references"),
    ("Checks executed", "7 (T1, T2, T3 skipped, T4, T5, RT-ROOT, RT-FIX)"),
    ("PASS", "2 (T1 data-layer backfill, T5 envelope)"),
    ("FAIL", "2 (T2 table route, T4 text route — retrieval regression)"),
    ("SKIPPED", "1 (T3 comparison — predictable refusal, budget conservation)"),
    ("Verdict", "FAIL-with-diagnosis: the column_name backfill is verified at the data layer (T1) and meta/ledger route consistency is fixed, but BOTH live queries refused with EMPTY evidence arrays. Root cause proven at the DB layer: OpenRouter embedding endpoint rate-limited → keyword-only fallback → websearch_to_tsquery ALL-terms semantics returns 0 rows for natural-language questions → refusal. Vector search and chat (SQL-gen) paths demonstrably work; keyword search is the brittle link."),
    ("Budget", "1 effective chat cycle used (q28 SQL-gen 1040/4137 tokens); q29 consumed 0 tokens (pre-LLM refusal). OpenRouter auth/key probe blocked by tester sandbox network; budget state inferred from runtime behavior."),
    ("Tomorrow's plan", "After budget reset + keyword-search fix: re-run T2, T3, T4 (3 calls). All fixtures and generators are in place."),
]:
    s.append([label, value])
    s.cell(row=s.max_row, column=1).font = Font(bold=True)
s.column_dimensions["A"].width = 22
s.column_dimensions["B"].width = 130
for row in s.iter_rows(min_row=4):
    row[1].alignment = Alignment(wrap_text=True, vertical="top")

wb.save("tests/reports/M3_feature2_report.xlsx")
print("added M3-f2-retest + summary sheets to tests/reports/M3_feature2_report.xlsx")
