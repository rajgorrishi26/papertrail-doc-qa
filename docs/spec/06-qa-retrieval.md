# 06 — Q&A Retrieval & Citation Verification

## Step 1 — Router (rule-based, deterministic)

Classify the question into `table` / `text` / `both`:

- **Table path** when the question matches numeric intent: metric words (revenue, spend, cost, growth, margin, count, total…) combined with years, company names, "how much/how many", comparisons ("compare", "vs", "difference"), or aggregations ("total", "average", "sum").
- **Text path** for narrative intent: "what", "describe", "summarize", "risks", "explain", "discuss", "outlook", "strategy".
- **Both** when signals conflict or both appear (e.g., "How much did the company spend on AI initiatives and what does it say about the risks?").
- Router returns a confidence; below threshold → `both`. (Cheap and safe: wasted retrieval costs little, a wrong path costs the answer.)

## Step 2 — Evidence gathering

Ownership first: evidence gathering only considers documents owned by the current user (admins may override) — this filter applies before everything below.

**Table path**
1. LLM (OpenRouter) generates SQL over a restricted view `vw_qa_cells` (columns: table_id, table_title, document_id, doc_filename, page_number, row_index, col_index, column_name, value_text, value_numeric).
2. Validator: single statement, must start with SELECT, no `;` chains, forbidden keywords (INSERT/UPDATE/DELETE/DROP/ALTER/GRANT), mandatory `LIMIT 200`. Executed with a read-only DB role.
3. Result cells are grouped by table; each group keeps `doc_id, page_number, table_id, table_title, markdown`.

**Text path**
1. Vector search: top 20 chunks by cosine similarity on the question's embedding.
2. Keyword search: TWO-TIER (retrieval regression fix). Tier 1 — strict `websearch_to_tsquery` (ANDed) top 20 by ts_rank; if that finds NOTHING, tier 2 — relaxed OR-query over the significant lexemes (stopwords stripped, term-count boost in the rank) top 8. Same shape/provenance either way; callers never see the tier choice.
3. Merge via Reciprocal Rank Fusion → **rerank via the reranker model (OpenRouter)** → keep top 8 chunks.
4. Each evidence item: chunk content + doc, page, bbox, kind.

## Step 3 — Answer drafting (OpenRouter, streaming)

System prompt contract (must be enforced verbatim in code):

- Answer ONLY from the numbered evidence items provided.
- End every claim/sentence containing a fact or number with a citation marker `[n]` pointing at the evidence item number.
- If evidence is insufficient: reply exactly with the refusal protocol (below), no invented content.
- Do arithmetic only on numbers present in the evidence.

Refusal protocol: output the marker `[[INSUFFICIENT_EVIDENCE]]` on its own line; backend replaces it with the user-facing refusal message and marks `refused=true`.

## Step 4 — Citation verification (before showing)

For each streamed claim + marker `[n]`:

- **Numbers:** the exact numeric value must exist in the cited evidence (cell value match, or appears in the table markdown / chunk text). Growth/computed numbers must be recomputable from cited values.
- **Claims:** key terms of the claim must be supported by the cited chunk/table (token overlap threshold; tables pass if the value+label pair exists).
- **Pass** → citation kept with `verified=true`, bbox from the evidence item.
- **Fail** → try the next-best evidence item for that claim; if none verifies, the claim is dropped from the answer. Dropped claims are logged.
- If everything gets dropped (or evidence was empty) → full refusal.

## Step 5 — Response

- SSE: `meta` → `evidence` → `delta`… → `citations` (verified, with bbox) → `done`.
- `query_logs` row + `citations` rows written before `done`.

## Edge cases

| Case | Behavior |
|---|---|
| No documents ready | immediate refusal: "no processed documents available" |
| Trap question, both paths empty | `evidence: []` → refusal |
| LLM returns numbers without markers | backend attempts to attach citations by matching evidence; unmatched numbers are stripped (never shown uncited) |
| SQL invalid after 2 repair attempts | fall back to text path; log the failure |
| Duplicate uploads of same file | allowed; treated as separate documents |
| Question-embed call rate-limited (429) | TEMPORARY degradation: keyword-only retrieval (two-tier keyword search, top 8, no RRF) instead of failing the question — the SSE `meta` event carries `"degraded": true` so the refusal is never silent; full dual-path resumes when the budget resets; other embed failures still surface |
| Ingestion embed 429 with `X-RateLimit-Remaining: 0` (daily cap) | budget circuit breaker: document pauses (`status = 'rate_limited'`, pending units kept), celery-beat wakes every 15 min and auto-resumes; manual Retry is the immediate kick |
| Chat provider = Z.ai (TEMPORARY test override) | `CHAT_PROVIDER=zai` routes chat calls (draft + SQL gen) to the Z.ai GLM endpoint — same OpenAI-compatible shape; embeddings unaffected |

## Metrics recorded per query

route, tokens_in/out, latency_ms, refused, citation_count, verified_ratio, dropped_claims.
