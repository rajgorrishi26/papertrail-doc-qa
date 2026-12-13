"use client";
// Expandable detail panel (spec 07 Screen 1, v3 look): per-page statuses,
// extracted tables with markdown preview, warnings (kind + page + message),
// and the token/second ledger. Fetching lives in hooks/useDocumentDetail
// (components render from hooks — spec 07 rule); loads once on expand, and
// the parent refreshes it via a `version` bump.

import { useDocumentDetail } from "../../hooks/useDocumentDetail";

// Page cells: tinted text by checkpoint status (v3 readable colors).
const PAGE_COLORS = {
  done: "text-[#4ade80]",
  processing: "text-[#60a5fa]",
  pending: "text-[#9aa7b5]",
  failed: "text-[#f87171]",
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
  // Muted small-caps label (typography hierarchy, polish pass).
  return <p className="section-label mb-1">{children}</p>;
}

export default function DocumentDetails({ documentId, version = 0 }) {
  const { detail, error } = useDocumentDetail(documentId, version);

  if (error) {
    return <p className="text-sm text-[#f87171]">{error}</p>;
  }
  if (!detail) {
    return <p className="text-sm text-[#9aa7b5]">Loading details…</p>;
  }

  return (
    <div className="space-y-4 rounded-lg border border-[#2a3340] bg-[#222a33] p-4 text-[13.5px]">
      {/* Pages — one tinted number per page, by checkpoint status. */}
      <div>
        <SectionLabel>Pages</SectionLabel>
        <div className="num flex flex-wrap gap-x-3 gap-y-1">
          {detail.pages.map((page) => (
            <span
              key={page.page_number}
              title={`Page ${page.page_number}: ${page.status}${page.has_warnings ? " (warnings)" : ""}`}
              className={PAGE_COLORS[page.status] || PAGE_COLORS.pending}
            >
              {page.page_number}
            </span>
          ))}
          {detail.pages.length === 0 && <span className="text-[#9aa7b5]">No pages recorded.</span>}
        </div>
      </div>

      {/* Tables — markdown preview per extracted grid (spec FR4). */}
      <div>
        <SectionLabel>
          Tables {detail.tables.length === 0 && <span className="font-normal normal-case">— none extracted</span>}
        </SectionLabel>
        {detail.tables.map((table) => (
          <div key={table.table_id} className="mb-2 rounded-lg border border-[#2a3340] bg-[#1a2029] p-3">
            <p className="num text-xs text-[#9aa7b5]">
              {table.title || "Untitled table"} · {table.status} · {table.n_rows ?? "?"}×{table.n_cols ?? "?"}
            </p>
            <pre className="num mt-1 overflow-x-auto whitespace-pre text-xs text-[#e8eef5]">
              {table.markdown}
            </pre>
          </div>
        ))}
      </div>

      {/* Warnings — the honesty ledger (NFR2): kind + page + message. */}
      <div>
        <SectionLabel>
          Warnings {detail.warnings.length === 0 && <span className="font-normal normal-case">— none</span>}
        </SectionLabel>
        {detail.warnings.map((warning, index) => (
          <p key={index} className="num text-[13px] text-[#fbbf24]">
            {WARNING_KIND_LABELS[warning.kind] || warning.kind}
            {warning.page_number ? ` (p.${warning.page_number})` : ""}:{" "}
            <span className="text-[#9aa7b5]">{warning.message}</span>
          </p>
        ))}
      </div>

      {/* Ledger (NFR1): cost/processing numbers for this document. */}
      <p className="num text-xs text-[#9aa7b5]">
        {detail.tokens_used ?? 0} tokens · {(detail.seconds_spent ?? 0).toFixed(1)}s · v{detail.current_version}
      </p>
    </div>
  );
}
