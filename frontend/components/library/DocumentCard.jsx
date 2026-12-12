"use client";
// One library row (spec 07 Screen 1 + design language v2): compact grid row —
// file icon, name + source, status dot, figures, inline flags, actions.
// Details expand below the row as a second row (list, not card grid).
//
// HARD UI INVARIANT (visual QA, spec 09): nothing overlaps; text either fits
// or truncates with ellipsis; buttons never wrap. Enforced by construction:
//   * min-height (never fixed height) — content can grow without clipping;
//   * the name cell has min-width:0 and the filename truncates; the source
//     badge is shrink-0 NEXT to it (never over the status column);
//   * buttons are white-space:nowrap (.btn) and the actions column is
//     auto-width — it always fits its content;
//   * flexible columns carry minmax() minimums sized to the widest honest
//     content; below that the rows container scrolls horizontally (page.jsx)
//     instead of letting cells overlap.

import { useState } from "react";
import StatusChip from "./StatusChip";
import DocumentDetails from "./DocumentDetails";

// Inline stroke icon (spec v2: no emoji) — the document glyph from the mockup.
function FileIcon() {
  return (
    <svg viewBox="0 0 24 24" className="icon" aria-hidden="true">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <path d="M14 2v6h6" />
    </svg>
  );
}

// Warning triangle (lucide-style) — replaces the retired ⚠ emoji.
function WarnIcon() {
  return (
    <svg viewBox="0 0 24 24" className="icon" aria-hidden="true">
      <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
      <path d="M12 9v4" />
      <path d="M12 17h.01" />
    </svg>
  );
}

// Chevron for the (icon-only) Details toggle — keeps the actions column narrow.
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

  return (
    <div>
      <div
        className="grid min-h-[44px] items-center gap-2.5 px-3 py-1 text-[12.5px]"
        style={{ gridTemplateColumns: "24px minmax(160px, 1.6fr) 120px 130px minmax(96px, 1fr) auto" }}
      >
        <span className="muted">
          <FileIcon />
        </span>

        {/* Name cell: min-w-0 + truncate — the filename yields, the source
            badge never does (that was the collision in the broken layout). */}
        <span className="flex min-w-0 items-center gap-2">
          <span className="truncate" title={doc.filename}>
            {doc.filename}
          </span>
          <span className="shrink-0 text-[11px] text-[#8b949e]">
            {SOURCE_LABELS[doc.source] || doc.source}
          </span>
        </span>

        <StatusChip document={doc} />

        <span className="num text-[#8b949e]">
          {/* Meta column = static facts only while processing — the chip
              already owns "x/y" (dedupe decision); version needs the list
              payload's current_version (added to fn_documents_list). */}
          {doc.pages_total
            ? `${doc.pages_total} pages${doc.status === "processing" ? "" : ` · v${doc.current_version ?? 1}`}`
            : "—"}
        </span>

        <span className="num text-[#8b949e]">
          {hasWarnings && (
            <span>
              <span className="text-[#c7a44a]">
                <WarnIcon /> {doc.warning_count}
              </span>{" "}
              ·{" "}
            </span>
          )}
          {hasFailedPages && <span className="text-[#c75a5a]">{doc.pages_failed} failed</span>}
          {!hasWarnings && !hasFailedPages && "—"}
        </span>

        <span className="flex justify-end gap-1.5">
          {/* Q&A workspace arrives in M5 — disabled placeholder until then. */}
          <button type="button" className="btn" disabled title="Opens with the Q&A workspace (M5)">
            Open Q&amp;A
          </button>
          {/* Version update arrives in M2 — roadmap placeholder, no dead calls. */}
          <button type="button" className="btn" disabled title="Version update — arrives in M2">
            Update
          </button>
          {hasFailedPages && (
            // RETRY GOES LIVE IN M2 (POST /api/documents/{id}/retry doesn't
            // exist yet): until then it's a placeholder — remove `disabled`
            // (restore disabled={retrying}) in the M2 commit; handleRetry
            // below stays wired so that flip is one line.
            <button
              type="button"
              className="btn"
              disabled
              title="Retry failed pages — arrives in M2"
              onClick={handleRetry}
            >
              Retry failed
            </button>
          )}
          <button
            type="button"
            className="btn px-2"
            onClick={() => setDetailsOpen((open) => !open)}
            title="Details"
          >
            <ChevronIcon open={detailsOpen} />
          </button>
        </span>
      </div>

      {retryError && (
        <p className="px-3 pb-1 text-xs text-[#c75a5a]">{retryError}</p>
      )}

      {detailsOpen && (
        <div className="border-b border-[#1d2126] px-3 py-2">
          <DocumentDetails documentId={doc.id} version={version} />
        </div>
      )}
    </div>
  );
}
