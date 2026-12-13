"use client";
// Evidence panel (spec 07 Screen 2, polish pass): COLLAPSIBLE — the header
// row ("Evidence · N sources consulted") toggles the numbered provenance
// blocks; a block click jumps the viewer. Pure rendering; the open/closed
// state lives in ChatPane (persists across turns of one session).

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

export default function EvidencePanel({ evidence, onCite, open, onToggle }) {
  const count = evidence ? evidence.length : 0;

  return (
    <div className="mb-3">
      <button
        type="button"
        className="flex w-full items-center justify-between rounded-lg border border-[#2a3340] bg-[#161b22] px-3.5 py-2 text-xs text-[#9aa7b5] transition-colors hover:border-[#4a5563] hover:bg-[#1e2630]"
        onClick={onToggle}
      >
        <span>
          Evidence · {count} source{count === 1 ? "" : "s"} consulted
        </span>
        <svg
          viewBox="0 0 24 24"
          className="icon transition-transform"
          style={{ transform: open ? "rotate(180deg)" : "none" }}
          aria-hidden="true"
        >
          <path d="m6 9 6 6 6-6" />
        </svg>
      </button>

      {open && (
        <div className="mt-2 space-y-2">
          {count === 0 && (
            <p className="text-xs text-[#9aa7b5]">No evidence matched this question.</p>
          )}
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
      )}
    </div>
  );
}
