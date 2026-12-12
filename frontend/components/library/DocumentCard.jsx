"use client";
// One document card (spec 07 Screen 1): identity, live status chip, progress
// bar, warning/failed badges, and actions. The Details panel is a child
// component that fetches its own detail when expanded (keeps this card cheap);
// `version` bumps after mutations so open panels re-fetch.

import { useState } from "react";
import StatusChip from "./StatusChip";
import DocumentDetails from "./DocumentDetails";

const SOURCE_LABELS = {
  edgar: "EDGAR",
  pubtabnet: "PubTabNet",
  docvqa: "DocVQA",
  other: "Other",
};

export default function DocumentCard({ document: doc, onRetry, retrying, version }) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [retryError, setRetryError] = useState(null);

  const progress =
    doc.pages_total > 0 ? Math.round(((doc.pages_done ?? 0) / doc.pages_total) * 100) : 0;
  const hasFailedPages = (doc.pages_failed ?? 0) > 0;
  const hasWarnings = (doc.warning_count ?? 0) > 0;

  async function handleRetry() {
    setRetryError(null);
    try {
      await onRetry(doc);
    } catch (err) {
      // 409 while processing / network failure — show it on this card only.
      setRetryError(err.message);
    }
  }

  return (
    <div className="rounded-lg border border-gray-800 bg-gray-900 p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate font-medium text-gray-100" title={doc.filename}>
            {doc.filename}
          </p>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <span className="rounded bg-gray-800 px-2 py-0.5 text-xs text-gray-400">
              {SOURCE_LABELS[doc.source] || doc.source}
            </span>
            <StatusChip document={doc} />
            {hasWarnings && (
              <span className="rounded bg-amber-950 px-2 py-0.5 text-xs text-amber-300">
                ⚠ {doc.warning_count} warning{doc.warning_count === 1 ? "" : "s"}
              </span>
            )}
            {hasFailedPages && (
              <span className="rounded bg-red-950 px-2 py-0.5 text-xs text-red-300">
                {doc.pages_failed} page{doc.pages_failed === 1 ? "" : "s"} failed
              </span>
            )}
          </div>
        </div>
      </div>

      {doc.status === "processing" && doc.pages_total > 0 && (
        <div className="mt-3">
          <div className="h-1.5 w-full overflow-hidden rounded bg-gray-800">
            <div
              className="h-full rounded bg-blue-500 transition-all"
              style={{ width: `${progress}%` }}
            />
          </div>
          <p className="mt-1 text-xs text-gray-500">
            {doc.pages_done ?? 0}/{doc.pages_total} pages
          </p>
        </div>
      )}

      <div className="mt-3 flex items-center gap-2">
        {/* Q&A workspace arrives in M5 — placeholder link until then. */}
        <span
          className="cursor-not-allowed rounded border border-gray-700 px-3 py-1.5 text-xs text-gray-500"
          title="Opens with the Q&A workspace (M5)"
        >
          Open Q&amp;A
        </span>
        {hasFailedPages && (
          <button
            type="button"
            onClick={handleRetry}
            disabled={retrying}
            className="rounded border border-amber-700 px-3 py-1.5 text-xs text-amber-300 hover:bg-amber-950 disabled:opacity-50"
          >
            {retrying ? "Retrying…" : "Retry"}
          </button>
        )}
        <button
          type="button"
          onClick={() => setDetailsOpen((open) => !open)}
          className="rounded border border-gray-700 px-3 py-1.5 text-xs text-gray-300 hover:bg-gray-800"
        >
          {detailsOpen ? "Hide details" : "Details"}
        </button>
      </div>

      {retryError && <p className="mt-2 text-xs text-red-400">{retryError}</p>}

      {detailsOpen && <DocumentDetails documentId={doc.id} version={version} />}
    </div>
  );
}
