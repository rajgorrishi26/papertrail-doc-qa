"use client";
// Expandable detail panel (spec 07 Screen 1): per-page statuses, extracted
// tables with markdown preview, warnings (kind + page + message), and the
// token/second stats. Owns its fetching — the card stays cheap; loads once
// on expand, and the parent can refresh it via a `version` prop change.

import { useEffect, useState } from "react";
import { ApiError, fetchDocumentDetail } from "../../lib/api";

// Page chip colors mirror the status map (page statuses: pending/processing/
// done/failed/removed — spec 03).
const PAGE_STYLES = {
  done: "bg-green-900 text-green-300",
  processing: "bg-blue-900 text-blue-300",
  pending: "bg-gray-800 text-gray-400",
  failed: "bg-red-900 text-red-300",
  removed: "bg-gray-800 text-gray-600 line-through",
};

const WARNING_KIND_LABELS = {
  split_table: "Split table",
  low_confidence_ocr: "Low-confidence OCR",
  unparseable_section: "Unparseable section",
  figure_without_caption: "Figure without caption",
  other: "Warning",
};

export default function DocumentDetails({ documentId, version = 0 }) {
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState(null);

  // Re-fetch when the panel opens (or version bumps, e.g. after a retry).
  useEffect(() => {
    let cancelled = false;
    setError(null);
    fetchDocumentDetail(documentId)
      .then((data) => {
        if (!cancelled) setDetail(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "Failed to load details.");
      });
    return () => {
      cancelled = true;   // unmount race: don't set state after close
    };
  }, [documentId, version]);

  if (error) {
    return <p className="mt-3 rounded bg-gray-950 p-3 text-sm text-red-400">{error}</p>;
  }
  if (!detail) {
    return <p className="mt-3 text-sm text-gray-500">Loading details…</p>;
  }

  return (
    <div className="mt-3 space-y-4 rounded bg-gray-950 p-3 text-sm">
      {/* Pages — one chip per page, colored by checkpoint status. */}
      <div>
        <p className="mb-1 font-medium text-gray-300">Pages</p>
        <div className="flex flex-wrap gap-1">
          {detail.pages.map((page) => (
            <span
              key={page.page_number}
              title={`Page ${page.page_number}: ${page.status}${page.has_warnings ? " (warnings)" : ""}`}
              className={`rounded px-1.5 py-0.5 text-xs ${PAGE_STYLES[page.status] || PAGE_STYLES.pending}`}
            >
              {page.page_number}
            </span>
          ))}
          {detail.pages.length === 0 && <span className="text-gray-500">No pages recorded.</span>}
        </div>
      </div>

      {/* Tables — markdown preview per extracted grid (spec FR4). */}
      <div>
        <p className="mb-1 font-medium text-gray-300">
          Tables {detail.tables.length === 0 && <span className="font-normal text-gray-500">(none extracted)</span>}
        </p>
        {detail.tables.map((table) => (
          <div key={table.table_id} className="mb-2 rounded border border-gray-800 p-2">
            <p className="text-xs text-gray-400">
              {table.title || "Untitled table"} · {table.status} · {table.n_rows ?? "?"}×{table.n_cols ?? "?"}
            </p>
            <pre className="mt-1 overflow-x-auto whitespace-pre text-xs text-gray-200">
              {table.markdown}
            </pre>
          </div>
        ))}
      </div>

      {/* Warnings — the honesty ledger (NFR2): kind + page + message. */}
      <div>
        <p className="mb-1 font-medium text-gray-300">
          Warnings {detail.warnings.length === 0 && <span className="font-normal text-gray-500">(none)</span>}
        </p>
        {detail.warnings.map((warning, index) => (
          <p key={index} className="text-xs text-amber-300">
            {WARNING_KIND_LABELS[warning.kind] || warning.kind}
            {warning.page_number ? ` (page ${warning.page_number})` : ""}: {warning.message}
          </p>
        ))}
      </div>

      {/* Stats (NFR1): cost/ledger numbers for this document. */}
      <p className="text-xs text-gray-500">
        Tokens used: {detail.tokens_used ?? 0} · Processing time: {(detail.seconds_spent ?? 0).toFixed(1)}s ·
        Version: {detail.current_version}
      </p>
    </div>
  );
}
