"use client";
// Evidence panel (spec 07 Screen 2): the numbered provenance blocks shown
// BEFORE the answer streams ("looking at…" state). One block per evidence
// item — kind chip (table/prose), source + page, and (for tables) the
// markdown preview. Pure rendering.

const KIND_CLASSES = {
  table: "b-partial",       // amber tint — tables are the structured view
  prose: "b-queued",        // gray tint — narrative chunks
  caption: "b-queued",
};

const KIND_LABELS = {
  table: "table",
  prose: "prose",
  caption: "caption",
};

export default function EvidencePanel({ evidence, onCite }) {
  if (!evidence || evidence.length === 0) {
    return (
      <p className="mb-3 rounded-lg border border-[#2a3340] bg-[#161b22] px-3.5 py-2.5 text-xs text-[#9aa7b5]">
        No evidence matched this question.
      </p>
    );
  }

  return (
    <div className="mb-3 space-y-2">
      {evidence.map((item, index) => {
        const number = index + 1;   // [n] markers index this array 1-based
        const kindClass = KIND_CLASSES[item.kind] || "b-queued";
        return (
          <button
            key={item.chunk_id ?? `table-${item.table_id ?? number}`}
            type="button"
            className="block w-full rounded-lg border border-[#2a3340] bg-[#161b22] px-3.5 py-2.5 text-left text-xs text-[#9aa7b5] transition-colors hover:border-[#4a5563] hover:bg-[#1e2630]"
            onClick={() => onCite && onCite(number)}
            title="Jump to this source in the viewer"
          >
            <span className="num mr-2 font-semibold text-[#e8eef5]">[{number}]</span>
            <span className={`badge mr-2 ${kindClass}`}>{KIND_LABELS[item.kind] || item.kind}</span>
            <span className="num">{item.doc_filename} · page {item.page_number}</span>
            {item.kind === "table" && item.table_id != null && (
              <span className="num"> · table #{item.table_id}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}
