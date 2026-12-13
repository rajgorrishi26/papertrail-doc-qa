# 03 — Data Model (Postgres)

Extension: `CREATE EXTENSION IF NOT EXISTS vector;`

## Naming conventions (mandatory, apply to every table)

- **Primary key:** `<table_singular>_id` — e.g. `documents.document_id`, `chunks.chunk_id`, `query_logs.query_log_id`. A bare `id` is forbidden.
- **PK type:** `BIGINT GENERATED ALWAYS AS IDENTITY` on every table — small, fast, index-friendly for our insert-heavy pipeline. (If the app is ever deployed publicly, add a random public token only on externally-shared rows — documents, query_logs — instead of paying the UUID tax on all rows.)
- **Foreign key:** named exactly after the referenced PK and also `bigint` — FK to `documents` is always `document_id`; FK to `tables` is always `table_id`. Role-prefixed exception: an FK to `users` may take its role name — `owner_id` (references `users.user_id`) when the meaning is ownership rather than generic user reference.
- **Functions & procedures:** reads are functions named `fn_<domain>_<action>` (e.g., `fn_documents_list`); writes are procedures named `sp_<domain>_<action>` (e.g., `sp_documents_create`). The Python gateway `execute_query(kind, name, params)` is their only caller — no SQL anywhere else.
- **Migrations (Flyway):** `db/migrations/V<n>__*.sql` = versioned schema, immutable once committed (corrections go in a new V-file); `R__*.sql` = repeatable functions/procedures, re-run automatically when the file's checksum changes. Applied by a one-shot Flyway container on startup.
- **Mandatory timestamp trio on every table:**
  - `created_at timestamptz NOT NULL DEFAULT now()` — set once on insert.
  - `updated_at timestamptz NOT NULL DEFAULT now()` — refreshed on every modification.
  - `deleted_at timestamptz NULL` — `NULL` = active row; set = **soft-deleted**. Soft-deleted rows are excluded from ALL active queries and are never returned by any endpoint.
- Soft delete is the only delete. No code path issues a hard `DELETE` on business rows (see Rules).

## documents
| Column | Type | Notes |
|---|---|---|
| document_id | bigint identity PK | |
| owner_id | bigint FK → users (role-prefixed) | who owns this document |
| filename | text | original name |
| storage_path | text | PDF file of the current version |
| file_hash | text | SHA-256 of current version's bytes (mirrors latest document_versions row) |
| source | text | `edgar` / `pubtabnet` / `docvqa` / `other` |
| status | text | `queued` `processing` `ready` `partial` `failed` `rate_limited` (budget circuit breaker — a PAUSE: pending units resume via the 15-min auto-resume wake; never treated as an error) |
| total_pages | int | detected after open |
| current_version | int | latest applied version number, starts at 1; increments on update |
| tokens_used | int | cumulative LLM tokens (per-run details live in query_logs) |
| seconds_spent | real | cumulative processing time |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio; deleted_at NULL = active |

## document_versions
| Column | Type | Notes |
|---|---|---|
| document_version_id | bigint identity PK | |
| document_id | bigint FK → documents | |
| version_no | int | 1, 2, 3… |
| storage_path | text | that version's PDF file (kept so historical citations open) |
| file_hash | text | SHA-256 of that file's bytes |
| page_count | int | |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |
| UNIQUE(document_id, version_no) | | |
| Index on file_hash | | duplicate guard compares against ALL versions of ALL documents |

## pages
| Column | Type | Notes |
|---|---|---|
| page_id | bigint identity PK | |
| document_id | bigint FK → documents | |
| version_no | int | which document version this page belongs to |
| page_hash | text nullable | SHA-256 of the page's normalized extracted text — drives update diffing |
| page_number | int | 1-based |
| is_scanned | bool | OCR was/would be needed |
| ocr_confidence | real nullable | average OCR word confidence |
| status | text | `pending` `processing` `done` `failed` `removed` |
| has_warnings | bool | denormalized for quick UI badges |
| last_error | text nullable | |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |
| UNIQUE(document_id, version_no, page_number) | | |

## chunks (semantic view)
| Column | Type | Notes |
|---|---|---|
| chunk_id | bigint identity PK | |
| document_id | bigint FK → documents | |
| version_no | int | document version this chunk belongs to |
| page_number | int | |
| kind | text | `prose` `caption` `table_summary` |
| content | text | chunk text |
| embedding | vector(384) | local sentence-transformers dim |
| bbox | jsonb nullable | `{x, y, w, h}` page coordinates |
| confidence | real | extraction confidence |
| tsv | tsvector | generated full-text column |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |
| Indexes | | IVFFlat/HNSW on embedding; GIN on tsv |

## tables (structured view — extracted document tables)
| Column | Type | Notes |
|---|---|---|
| table_id | bigint identity PK | |
| document_id | bigint FK → documents | |
| version_no | int | document version this table belongs to |
| title | text nullable | caption/nearby heading if found |
| page_start / page_end | int | supports cross-page tables |
| n_rows / n_cols | int | |
| markdown | text | human-readable rendering (UI + answer context) |
| status | text | `parsed` `partial` `failed` |
| confidence | real | extractor score |
| warning | text nullable | why partial/failed |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |

## table_cells
| Column | Type | Notes |
|---|---|---|
| table_cell_id | bigint identity PK | |
| table_id | bigint FK → tables | |
| row_index | int | 0 = header row |
| col_index | int | |
| column_name | text | header label for this column |
| value_text | text | raw cell value |
| value_numeric | numeric nullable | parsed number, NULL if non-numeric |
| page_number | int | where this cell was found |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |
| Index | | (table_id, row_index, col_index); (column_name) |

## figures
| Column | Type | Notes |
|---|---|---|
| figure_id | bigint identity PK | |
| document_id / page_number | | provenance |
| version_no | int | document version this figure belongs to |
| bbox | jsonb | region on page |
| file_path | text | extracted image |
| caption | text nullable | |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |

## warnings (no silent data loss)
| Column | Type | Notes |
|---|---|---|
| warning_id | bigint identity PK | |
| document_id | bigint FK → documents | |
| page_number | int nullable | |
| kind | text | `split_table` `low_confidence_ocr` `unparseable_section` `figure_without_caption` `other` |
| message | text | human-readable |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |

## ingestion_units (checkpointing)
| Column | Type | Notes |
|---|---|---|
| ingestion_unit_id | bigint identity PK | |
| document_id | bigint FK → documents | |
| version_no | int | which version this unit processes |
| unit_type | text | `page` |
| unit_key | int | page number |
| status | text | `pending` `processing` `done` `failed` |
| attempts | int | max 3 |
| error | text nullable | last error |
| started_at / finished_at | timestamptz nullable | execution window |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |
| UNIQUE(document_id, version_no, unit_type, unit_key) | | |

## query_logs
| Column | Type | Notes |
|---|---|---|
| query_log_id | bigint identity PK | |
| owner_id | bigint FK → users (role-prefixed), nullable during M1 pre-auth interim (V5) | who asked this question |
| question | text | |
| route | text | `table` `text` `both` `refused` |
| answer | text | final answer text |
| refused | bool | |
| tokens_in / tokens_out | int | |
| latency_ms | int | |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |

## citations
| Column | Type | Notes |
|---|---|---|
| citation_id | bigint identity PK | |
| query_log_id | bigint FK → query_logs | |
| claim | text | the sentence/number being supported |
| document_id | bigint FK → documents | |
| page_number | int | |
| table_id | bigint nullable | when citing a table |
| bbox | jsonb nullable | exact highlight region |
| verified | bool | post-verification flag |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |

## eval_questions
| Column | Type | Notes |
|---|---|---|
| eval_question_id | bigint identity PK | |
| category | text | `numeric_lookup` `cross_doc` `narrative` `trap` |
| question | text | |
| expected_facts | jsonb | expected values/points (nullable for traps) |
| unanswerable | bool | true for traps |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |

## eval_runs (M6 — the evaluation harness's point-in-time snapshots)
| Column | Type | Notes |
|---|---|---|
| eval_run_id | bigint identity PK | |
| owner_id | bigint NULL FK → users | NULL = pre-auth run (visible to admins only — no backfill, no magic data rewriting) |
| question | text | the suite question that was asked |
| expected_answer | text | ground truth the harness grades against |
| actual_answer | text NULL | what the system answered (NULL = failed run) |
| route | text NULL | table / text / both / refused |
| tokens_in / tokens_out | int NULL | per-run ledger |
| latency_ms | int NULL | |
| match_score | real NULL | 0–1 graded match (M6 badge: ≥0.8 green / ≥0.5 amber / else red) |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio; soft delete |

## eval_results
| Column | Type | Notes |
|---|---|---|
| eval_result_id | bigint identity PK | |
| run_id | bigint | groups one evaluation run |
| eval_question_id | bigint FK → eval_questions | |
| passed | bool | |
| detail | jsonb | expected vs actual, citation checks |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |

## users
| Column | Type | Notes |
|---|---|---|
| user_id | bigint identity PK | |
| email | text | login identity, UNIQUE (among non-deleted rows) |
| password_hash | text | bcrypt hash — the plain password is never stored |
| full_name | text nullable | display name |
| role | text | `admin` / `user` (M1A: default 'user', CHECK-constrained; the FIRST registered user becomes admin — an application rule, no seeded credentials) |
| is_active | bool | deactivated users cannot log in; their tokens stop refreshing |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |

## refresh_tokens
| Column | Type | Notes |
|---|---|---|
| refresh_token_id | bigint identity PK | |
| user_id | bigint FK → users | |
| token_hash | text | SHA-256 of the token — the raw token is NEVER stored |
| expires_at | timestamptz | hard expiry (~30 days) |
| revoked_at | timestamptz nullable | set = cancelled (logout, rotation, theft detection) |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |
| Indexes | | (user_id); (token_hash) |

## password_resets
| Column | Type | Notes |
|---|---|---|
| password_reset_id | bigint identity PK | |
| user_id | bigint FK → users | |
| token_hash | text | single-use, ~30-minute life |
| expires_at | timestamptz | |
| used_at | timestamptz nullable | set when consumed |
| created_at / updated_at / deleted_at | timestamptz | mandatory trio |

## Rules

- **Active-content rule:** retrieval, Q&A evidence, library views and stats read ONLY rows where `deleted_at IS NULL` AND `version_no` matches the document's `current_version`. Soft-deleted rows (deleted_at set, or superseded version) are retained solely so historical citations still verify and highlight against their kept PDF file.
- **Ownership rule:** every document and query_log carries `owner_id`; all child rows inherit protection through their document. Active queries filter `owner_id = current_user` unless the caller is an admin (explicit `?all=true` override).
- **Deletion is always soft:** deleting a document sets `documents.deleted_at`; the document disappears from every active view, its rows and files stay so past citations still open. A scheduled purge job (optional, off by default) is the only sanctioned hard-delete path.
- **Exact duplicate guard:** a NEW upload whose file_hash matches any stored `document_versions.file_hash` (across all documents) → rejected `409`, zero processing.
- Re-processing a page **replaces** that page's chunks/tables/cells (idempotent), never duplicates.
- Migrations live in `backend/migrations/` and run on container start.
