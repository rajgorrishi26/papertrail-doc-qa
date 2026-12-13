"use client";
// One library row (spec 07 Screen 1 + v3 + RESPONSIVE PASS): TWO layouts of
// the same data — the invariant changed by user decision: horizontal
// scrolling is OUT; below lg the row RE-FLOWS into a stacked two-line layout
// instead of scrolling or overlapping.
//   * <lg  (base): line 1 = icon + name + status + actions (right-aligned);
//                  line 2 = figures + flags.
//   * ≥lg: the 6-column grid (status/figures/flags get fixed columns).
// Both share one set of handlers; hard invariants unchanged (min-width:0 +
// truncate on the filename, nowrap buttons, auto-width actions column).
//
// Grid math ≥lg (worst row = failed doc, 1024px viewport): container
// max-w-5xl 1024 → row inner = 1024 − 2 − 32 (px-4) = 990 → minus 5 gaps
// (14 × 5 = 70) = 920 for columns. Fixed: icon 28 + status 170 + figures
// 150 + actions worst ≈ 108 (labeled Open Q&A) + 34×3 (icons) + 24 (gaps)
// = 252 → 600 total → flexible budget 320 ≥ name 180 + flags 140 = 320 ✓
// (exact fit at minimums; fr adds slack above). No horizontal scroll at
// 1920 / 1366 / 1024 / 768 (768 uses the stacked layout).

import Link from "next/link";
import { useState } from "react";
import StatusChip from "./StatusChip";
import DocumentDetails from "./DocumentDetails";

function FileIcon({ className = "icon shrink-0 text-[#9aa7b5]" }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <path d="M14 2v6h6" />
    </svg>
  );
}

function WarnIcon() {
  return (
    <svg viewBox="0 0 24 24" className="icon shrink-0" aria-hidden="true">
      <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
      <path d="M12 9v4" />
      <path d="M12 17h.01" />
    </svg>
  );
}

function PencilIcon() {
  return (
    <svg viewBox="0 0 24 24" className="icon" aria-hidden="true">
      <path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z" />
    </svg>
  );
}

function RetryIcon() {
  return (
    <svg viewBox="0 0 24 24" className="icon" aria-hidden="true">
      <path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8" />
      <path d="M21 3v5h-5" />
    </svg>
  );
}

function ChevronIcon({ open }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className="icon transition-transform"
      style={{ transform: open ? "rotate(180deg)" : "none" }}
      aria-hidden="true"
    >
      <path d="m6 9 6 6 6-6" />
    </svg>
  );
}

const SOURCE_LABELS = {
  edgar: "EDGAR",
  pubtabnet: "PubTabNet",
  docvqa: "DocVQA",
  other: "Other",
};

export default function DocumentCard({ document: doc, onRetry, retrying, version }) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [retryError, setRetryError] = useState(null);

  const hasFailedPages = (doc.pages_failed ?? 0) > 0;
  const hasWarnings = (doc.warning_count ?? 0) > 0;

  async function handleRetry() {
    setRetryError(null);
    try {
      await onRetry(doc);
    } catch (err) {
      // 409 while processing / network failure — show it on this row only.
      setRetryError(err.message);
    }
  }

  const actions = (
    <span className="flex shrink-0 items-center justify-end gap-1">
      <Link href={`/qa/${doc.id}`} className="btn sm primary">
        Open Q&amp;A
      </Link>
      <button type="button" className="btn icon" disabled title="Version update — arrives with the update flow">
        <PencilIcon />
      </button>
      {hasFailedPages && (
        <button
          type="button"
          className="btn icon"
          onClick={handleRetry}
          disabled={retrying}
          title={retrying ? "Retrying failed pages…" : "Retry failed pages"}
        >
          <RetryIcon />
        </button>
      )}
      <button
        type="button"
        className="btn icon"
        onClick={() => setDetailsOpen((open) => !open)}
        title={detailsOpen ? "Hide details" : "Details"}
      >
        <ChevronIcon open={detailsOpen} />
      </button>
    </span>
  );

  const figuresFlags = (
    <span className="num flex items-center gap-3 text-[13px]">
      <span>
        {doc.pages_total
          ? `${doc.pages_total} pages${doc.status === "processing" ? "" : ` · v${doc.current_version ?? 1}`}`
          : "—"}
      </span>
      {hasWarnings && (
        <span className="text-[#fbbf24]">
          <WarnIcon /> {doc.warning_count}
        </span>
      )}
      {hasFailedPages && <span className="text-[#f87171]">{doc.pages_failed} failed</span>}
      {!hasWarnings && !hasFailedPages && <span className="text-[#9aa7b5]">—</span>}
    </span>
  );

  return (
    <div>
      {/* ---------- <lg: stacked two-line layout (re-flow, never scroll) --- */}
      <div className="row-lift shadow-card rounded-[10px] border border-[#2a3340] bg-[#1a2029] px-4 py-3 text-[14px] lg:hidden">
        <div className="flex items-center gap-2.5">
          <FileIcon />
          <span className="flex min-w-0 flex-1 items-center gap-2">
            <span className="truncate font-medium" title={doc.filename}>
              {doc.filename}
            </span>
            <span className="shrink-0 text-xs text-[#9aa7b5]">
              {SOURCE_LABELS[doc.source] || doc.source}
            </span>
          </span>
          <span className="min-w-0 shrink">
            <StatusChip document={doc} />
          </span>
          {actions}
        </div>
        <div className="mt-2">{figuresFlags}</div>
      </div>

      {/* ---------- ≥lg: the 6-column grid (single-line rows) ---------------
          Minimums are sized for the lg BOUNDARY (viewport 1024 → container
          984 → 880 column px after gaps): fixed 600 (incl. worst-case
          actions 252) + name 150 + flags 110 = 860 ≤ 880 — the grid fits at
          the exact lg breakpoint, no overflow window. (Micro-fix applied:
          the first pass used 180/140 minimums, which overflowed by 40px in
          the 1024–1064px viewport window; truncation covers the squeeze —
          both flexible cells already ellipsize.) */}
      <div
        className="row-lift shadow-card hidden min-h-[56px] items-center gap-3.5 rounded-[10px] border border-[#2a3340] bg-[#1a2029] px-4 py-2 text-[14px] lg:grid"
        style={{ gridTemplateColumns: "28px minmax(150px, 1.6fr) 170px 150px minmax(110px, 1fr) auto" }}
      >
        <FileIcon />

        <span className="flex min-w-0 items-center gap-2.5">
          <span className="truncate font-medium" title={doc.filename}>
            {doc.filename}
          </span>
          <span className="shrink-0 text-xs text-[#9aa7b5]">
            {SOURCE_LABELS[doc.source] || doc.source}
          </span>
        </span>

        {/* Status cell: min-width:0 — the badge truncates INSIDE its column
            (responsive pass fix: it can never bleed into the neighbor). */}
        <span className="min-w-0">
          <StatusChip document={doc} />
        </span>

        <span className="num text-[13px] text-[#9aa7b5]">
          {doc.pages_total
            ? `${doc.pages_total} pages${doc.status === "processing" ? "" : ` · v${doc.current_version ?? 1}`}`
            : "—"}
        </span>

        <span className="num flex min-w-0 items-center gap-3 text-[13px]">
          {hasWarnings && (
            <span className="text-[#fbbf24]">
              <WarnIcon /> {doc.warning_count}
            </span>
          )}
          {hasFailedPages && <span className="text-[#f87171]">{doc.pages_failed} failed</span>}
          {!hasWarnings && !hasFailedPages && <span className="text-[#9aa7b5]">—</span>}
        </span>

        {actions}
      </div>

      {retryError && (
        <p className="px-4 pb-1 text-sm text-[#f87171]">{retryError}</p>
      )}

      {detailsOpen && (
        <div className="px-4 pb-2">
          <DocumentDetails documentId={doc.id} version={version} />
        </div>
      )}
    </div>
  );
}
