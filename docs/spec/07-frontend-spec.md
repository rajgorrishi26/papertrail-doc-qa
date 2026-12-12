# 07 — Frontend Spec (Next.js + Tailwind + PDF.js)

## Screen 0 — Auth (`/login`, `/register`)

- Register form: email, full name, password (+ confirmation). Login form: email + password.
- Errors shown inline: wrong password (`401`), duplicate email (`409`), deactivated account (`403`).
- API client attaches the access token automatically; on `401` it silently calls `/auth/refresh` and retries once; on refresh failure → redirect to `/login`.
- Header shows the user's name, role badge, **Logout**, and **Logout everywhere**.
- **Admin page (`/admin`)**: user list with role and active toggles (admin only).

**Acceptance**
- [ ] Unauthenticated visit to any screen redirects to `/login`.
- [ ] Expired access token refreshes without user-visible interruption.
- [ ] User B cannot open user A's document URLs (`404`/`403`) and sees only their own library, history, and stats.
- [ ] Logout invalidates the session immediately; logout-everywhere kills all sessions.

## Screen 1 — Document Library (`/`)

Layout: header + upload zone + document grid/list.

**Upload zone**
- Drag-and-drop + click-to-browse, PDF only (client-side check + server validation).
- On success → card appears immediately with `queued`.

**Document card (each)**
- Filename, source badge (EDGAR / PubTabNet / DocVQA).
- Status chip: `Queued` / `Processing 12/50` (live via polling every 3s while processing) / `Ready` / `Partial` / `Failed`.
- Progress bar while processing.
- Badges: `⚠ 2 warnings`, `1 page failed`.
- Actions: **Open Q&A**, **Update** (upload a new version of this document — shows "N pages changed" diff result), **Retry** (visible when failed units exist), **Details** (expands: page-level statuses, extracted tables list with markdown preview, warnings list with kind + page + message, tokens/seconds stats).

**Acceptance**
- [ ] Upload → status appears instantly; progress updates without page reload. (Design language v2: progress is conveyed by the chip's "x/y" — no per-row progress bars.)
- [ ] Retry processes only failed pages (pages_done count does not reset).
- [ ] Warnings are visible with human-readable messages.
- [ ] Extracted tables viewable as markdown/grid.

## Screen 2 — Q&A Workspace (`/qa/{document_id?}`)

Split layout: left = chat (50%), right = PDF viewer (50%). Optional doc filter dropdown (all documents vs one).

**Left pane — chat**
- Input box + send; Enter submits.
- States shown in order: route badge (`Table lookup` / `Text search` / `Both`) → "Reviewing N sources…" (evidence arrived) → streaming answer text.
- Inline citation chips rendered from `[n]` markers: `[ReportA.pdf · p.45 · Table 3]` — clickable.
- Refusal renders in a distinct neutral style with the standard message; no citation chips.
- Prior questions load from history.

**Right pane — PDF.js viewer**
- Renders the original PDF via `GET /documents/{id}/file`.
- Page navigation (prev/next, jump-to-page input).
- Highlight overlay: absolutely-positioned semi-transparent rectangles computed from citation bbox coordinates (scaled to rendered page size).

**Citation click behavior**
1. Switch viewer document to the cited doc (if needed).
2. Jump to cited page.
3. Draw bbox rectangle(s) (table bbox or chunk bbox); fade after ~3s or until next click.

**Acceptance**
- [ ] Answer streams token-by-token (no full-block wait).
- [ ] Clicking a citation jumps pages and highlights the exact region/table.
- [ ] Refusals are clearly styled and contain no citation chips.
- [ ] Evidence panel shows which sources were consulted before generation.

## Screen 3 — Stats (`/stats`, optional but planned)

- Table per document: tokens, seconds, failed pages, warnings.
- Global cards: total queries, refusal rate, avg latency, tokens/day.

## Screen 4 — Evaluation (`/eval`)

- Button "Run evaluation suite" → progress → results table: question, category, pass/fail, detail.
- Serves Deliverable 3 visibly.

## File structure & rules (Next.js App Router)

```
frontend/
├── app/                    # one folder per screen: (auth)/login|register — public;
│                           # (app)/ = guarded: page (library), qa/[documentId], stats, eval, admin
├── components/             # library/ (UploadZone, DocumentCard, DocumentDetails),
│                           # qa/ (ChatPane, MessageBubble, CitationChip, EvidencePanel,
│                           #      RefusalBubble, PdfViewer), eval/, ui/ (atoms)
├── hooks/                  # useAuth, useDocuments (3s polling while processing),
│                           # useQueryStream (consumes the SSE event order)
├── lib/                    # ⭐ api.ts — THE single fetch wrapper (attaches JWT, auto-refresh
│                           #   on 401, retry once, redirect on refresh failure);
│                           #   sse.ts (manual stream reader — EventSource can't POST);
│                           #   citations.ts (parse [n] markers); highlight.ts (bbox→pixel math)
└── types/api.d.ts          # TS mirror of spec 04 — contract drift becomes a compile error
```

Rules:
- Routes are thin → components render from hooks → only `lib/api.ts` touches `fetch`. Same discipline as the backend (routes → services → gateway).
- `types/api.d.ts` changes only after spec 04 changes — spec-first applies to the frontend too.

## Design language (v2 — anti-"AI-generated" rules, user directive)

The UI must read as a hand-crafted developer tool (reference density: Linear / GitHub), NOT an AI-startup mockup. Mandatory:

- **No gradients, no glassmorphism, no glow shadows, no emoji icons.** Icons: inline stroke SVGs (lucide-style), 16px, stroke ~1.5.
- **One brand accent** (paper-amber ~#d4a72c) used sparingly; neutral grays for all surfaces; status colors ONLY for status chips (muted tones, ≤ 1 colored element per row).
- **Density:** compact rows (36–40px), 13px base font, `tabular-nums` for all figures; tables/lists preferred over card grids for tabular data.
- **Surfaces:** near-black neutrals (#0f1113 page, #16191d panels), hairline 1px borders (#262b31), radius ≤ 6px.
- **Typography:** system font stack; weights 400/500/600 only; no display headlines inside the app.
- **Copy:** plain product language. No marketing lines, no "Powered by AI", no sparkle emojis. Empty state = one sentence + one action.
- The M0-era placeholder look (emoji logo, GitHub-blue chips) is retired with M4.

## Design rules

- Tailwind; dark-friendly default theme; status colors: green ready, amber partial, red failed, gray queued, blue processing.
- All API access via a typed client module; SSE parsing isolated in one utility.
- Mobile: split view collapses to tabs (chat / document).
