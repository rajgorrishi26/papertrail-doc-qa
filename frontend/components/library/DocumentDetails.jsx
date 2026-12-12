"use client";
// Expandable detail panel (spec 07 Screen 1, v2 look): per-page statuses,
// extracted tables with markdown preview, warnings (kind + page + message),
// and the token/second ledger. Fetching lives in hooks/useDocumentDetail
// (components render from hooks — spec 07 rule); loads once on expand, and
// the parent refreshes it via a `version` bump.

import { useDocumentDetail } from "../../hooks/useDocumentDetail";

// Page cells: muted text + status color, tabular numbers (v2: no big chips).
const PAGE_COLORS = {
  done: "text-[#4a9e5c]",
  processing: "text-[#4a8fd4]",
  pending: "text-[#6e7681]",
  failed: "text-[#c75a5a]",
  removed: "text-[#6e7681] line-through",
};

const WARNING_KIND_LABELS = {
  split_table: "split table",
  low_confidence_ocr: "low-confidence OCR",
  unparseable_section: "unparseable section",
  figure_without_caption: "figure without caption",
  other: "warning",
};

function SectionLabel({ children }) {
  return <p className="mb-1 text-[11px] uppercase tracking-wide text-[#8b949e]">{children}</p>;
}

export default function DocumentDetails({ documentId, version = 0 }) {
  const { detail, error } = useDocumentDetail(documentId, version);

  if (error) {
    return <p className="text-xs text-[#c75a5a]">{error}</p>;
  }
  if (!detail) {
    return <p className="text-xs text-[#6e7681]">Loading details…</p>;
  }

  return (
    <div className="space-y-3 rounded border border-[#262b31] bg-[#131619] p-3 text-[12.5px]">
      {/* Pages — one muted number per page, colored by checkpoint status. */}
      <div>
        <SectionLabel>Pages</SectionLabel>
        <div className="num flex flex-wrap gap-x-2 gap-y-1">
          {detail.pages.map((page) => (
            <span
              key={page.page_number}
              title={`Page ${page.page_number}: ${page.status}${page.has_warnings ? " (warnings)" : ""}`}
              className={PAGE_COLORS[page.status] || PAGE_COLORS.pending}
            >
              {page.page_number}
            </span>
          ))}
          {detail.pages.length === 0 && <span className="text-[#6e7681]">No pages recorded.</span>}
        </div>
      </div>

      {/* Tables — markdown preview per extracted grid (spec FR4). */}
      <div>
        <SectionLabel>
          Tables {detail.tables.length === 0 && <span className="normal-case text-[#6e7681]">— none extracted</span>}
        </SectionLabel>
        {detail.tables.map((table) => (
          <div key={table.table_id} className="mb-2 rounded border border-[#262b31] p-2">
            <p className="num text-[11px] text-[#8b949e]">
              {table.title || "Untitled table"} · {table.status} · {table.n_rows ?? "?"}×{table.n_cols ?? "?"}
            </p>
            <pre className="num mt-1 overflow-x-auto whitespace-pre text-[11.5px] text-[#d7dde3]">
              {table.markdown}
            </pre>
          </div>
        ))}
      </div>

      {/* Warnings — the honesty ledger (NFR2): kind + page + message. */}
      <div>
        <SectionLabel>
          Warnings {detail.warnings.length === 0 && <span className="normal-case text-[#6e7681]">— none</span>}
        </SectionLabel>
        {detail.warnings.map((warning, index) => (
          <p key={index} className="num text-xs text-[#c7a44a]">
            {WARNING_KIND_LABELS[warning.kind] || warning.kind}
            {warning.page_number ? ` (p.${warning.page_number})` : ""}:{" "}
            <span className="text-[#8b949e]">{warning.message}</span>
          </p>
        ))}
      </div>

      {/* Ledger (NFR1): cost/processing numbers for this document. */}
      <p className="num text-[11px] text-[#8b949e]">
        {detail.tokens_used ?? 0} tokens · {(detail.seconds_spent ?? 0).toFixed(1)}s · v{detail.current_version}
      </p>
    </div>
  );
}
