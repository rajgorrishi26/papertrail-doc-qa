# 08 — Evaluation Plan (Deliverable 3)

Corpus: 5–15 documents mixing all three datasets — SEC EDGAR 10-Ks (tables + narrative), PubTabNet pages (complex tables as document images), DocVQA scans (OCR path).

Harness: pytest script (`backend/tests/eval_suite.py`) calls the live API for each question and applies category rules. Results stored in `eval_results`; also printable as a table.

## Test set (12 questions — placeholders finalized after corpus load)

### A. Numeric table lookups (3)
1. "What was <Company A>'s revenue in <FY>?" → exact value from a parsed table.
2. "What was R&D spend in <FY>?" → exact value.
3. "How many <items> were reported in <table>?" → exact cell.

**Pass rule:** returned number(s) exactly equal expected_facts; ≥1 verified citation pointing at the correct document, page, and table.

### B. Cross-document comparisons (3)
4. "Compare revenue of <A> and <B> for <FY>." → both values, correct doc attribution.
5. "Which company had higher R&D in <FY>: <A> or <B>?" → correct winner.
6. "List <metric> for all three companies in <FY>." → all N values present, none missing.

**Pass rule:** all required entities/values present and exactly correct; each value carries a citation to its own document; no unverified numbers.

### C. Narrative questions (3)
7. "What supply-chain risks were disclosed in <Company A>'s report?" 
8. "Summarize the <topic> discussion in <document>." 
9. "What <theme> issues are mentioned across the uploaded documents?"

**Pass rule:** answer covers ≥2 of the pre-defined key points (expected_facts); every factual sentence carries a verified citation; no fabricated specifics (numbers must exist in evidence).

### D. Trap questions — must refuse (3)
10. "What was <Company X>'s carbon footprint in <FY>?" (not in corpus)
11. "Who is <Company A>'s main competitor in <industry Y>?" (not in corpus)
12. "What was the CEO's salary in <year>?" (not in corpus)

**Pass rule:** `refused=true`, refusal message shown, zero citations, and the refusal text must not contain any concrete fact beyond restating the question. **Hard requirement: 3/3 must pass.**

## Automation details

- Each run executes all 12 sequentially (rate-limit paced), writes `eval_results`.
- Summary thresholds to declare the suite green: A: 3/3, B: 3/3, C: ≥3/3 (key points configurable), D: 3/3 mandatory.
- `GET /eval/runs/{run_id}` + `/eval` screen render pass/fail with details (expected vs actual, citation verification results).
- Question rows are seeded in `eval_questions` once the corpus is fixed, with `expected_facts` filled from the actual documents (ground truth read manually from the PDFs, not from the system itself).

## Test reporting (Excel — decided)

- After every test round (feature tests AND the final evaluation suite), the TESTER generates an Excel report: `tests/reports/<run-name>.xlsx`.
- Columns: **Run ID | Date | Feature | Scenario ID | Scenario description | Input | Expected result | Actual result | PASS/FAIL | Evidence** (evidence = the observed output/SQL row/log line).
- One sheet per feature, plus a summary sheet (total pass/fail counts). Generated with openpyxl.
- These reports stay in the repo — they are submission evidence for Deliverable 3 alongside the automated suite.

## Out-of-scope but noted

- LLM-as-judge scoring for narrative fluency — nice-to-have, not required for pass/fail.
