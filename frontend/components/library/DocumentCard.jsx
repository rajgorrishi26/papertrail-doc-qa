"use client";
// One library row (spec 07 Screen 1 + design language v3): rounded row card,
// hover lift, badge pills, inline flags, actions. Details expand below the
// row as a second row (list, not card grid).
//
// HARD UI INVARIANT (visual QA, spec 09): nothing overlaps; text either fits
// or truncates with ellipsis; buttons never wrap — enforced by construction:
// min-height rows (grow, never clip), min-width:0 + truncate on the filename
// only, nowrap on the button primitive, auto-width actions column, and the
// rows container scrolls horizontally below the grid minimums.

import Link from "next/link";
import { useState } from "react";
import StatusChip from "./StatusChip";
import DocumentDetails from "./DocumentDetails";

// Inline stroke icon (v3: no emoji) — the document glyph from the mockup.
function FileIcon() {
  return (
    <svg viewBox="0 0 24 24" className="icon shrink-0 text-[#9aa7b5]" aria-hidden="true">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <path d="M14 2v6h6" />
    </svg>
  );
}

// Warning triangle (lucide-style) — warnings are visible, never silent.
function WarnIcon() {
  return (
    <svg viewBox="0 0 24 24" className="icon shrink-0" aria-hidden="true">
      <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
      <path d="M12 9v4" />
      <path d="M12 17h.01" />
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

  return (
    <div>
      <div
        className="grid min-h-[56px] items-center gap-3.5 rounded-[10px] border border-[#2a3340] bg-[#1a2029] px-4 py-2 text-[14px] transition-colors hover:bg-[#1e2630]"
        style={{ gridTemplateColumns: "28px minmax(180px, 1.6fr) 170px 150px minmax(120px, 1fr) auto" }}
      >
        <FileIcon />

        {/* Name cell: min-w-0 + truncate — the filename yields, the source
            badge never does (no collisions, ever). */}
        <span className="flex min-w-0 items-center gap-2.5">
          <span className="truncate font-medium" title={doc.filename}>
            {doc.filename}
          </span>
          <span className="shrink-0 text-xs text-[#9aa7b5]">
            {SOURCE_LABELS[doc.source] || doc.source}
          </span>
        </span>

        <StatusChip document={doc} />

        <span className="num text-[13px] text-[#9aa7b5]">
          {/* Meta column = static facts only while processing — the badge
              already owns "x/y" (dedupe decision); version needs the list
              payload's current_version (added to fn_documents_list). */}
          {doc.pages_total
            ? `${doc.pages_total} pages${doc.status === "processing" ? "" : ` · v${doc.current_version ?? 1}`}`
            : "—"}
        </span>

        <span className="num text-[13px]">
          {hasWarnings && (
            <span className="text-[#fbbf24]">
              <WarnIcon /> {doc.warning_count} warning{doc.warning_count === 1 ? "" : "s"}
            </span>
          )}
          {hasWarnings && hasFailedPages && <span className="text-[#9aa7b5]"> · </span>}
          {hasFailedPages && <span className="text-[#f87171]">{doc.pages_failed} failed</span>}
          {!hasWarnings && !hasFailedPages && <span className="text-[#9aa7b5]">—</span>}
        </span>

        <span className="flex justify-end gap-2">
          {/* The Q&A workspace route EXISTS (M5) — real navigation now. */}
          <Link href={`/qa/${doc.id}`} className="btn sm">
            Open Q&amp;A
          </Link>
          {/* Version update flow is a later M2 item — roadmap placeholder. */}
          <button type="button" className="btn sm" disabled title="Version update — arrives with the update flow">
            Update
          </button>
          {hasFailedPages && (
            // RETRY IS LIVE (M2): POST /api/documents/{id}/retry re-enqueues
            // failed/stuck/pending units and dispatches page jobs.
            <button
              type="button"
              className="btn sm"
              onClick={handleRetry}
              disabled={retrying}
            >
              {retrying ? "Retrying…" : "Retry failed"}
            </button>
          )}
          <button
            type="button"
            className="btn sm"
            onClick={() => setDetailsOpen((open) => !open)}
          >
            {detailsOpen ? "Hide" : "Details"}
          </button>
        </span>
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
