"use client";
// Screen 2 — Q&A workspace (spec 07): chat left (52%), PDF viewer right
// (48%). Owns the glue state: the query stream (chat turns), the document
// detail (for the table preview card), and the current highlight.
//
// Citation click flow (spec 07): [n] → look up evidence item n-1 in the
// LATEST turn → chunk bbox → viewer overlay flash; table citation (bbox
// null, table_id set) → whole-page flash + the table's markdown preview
// card beside the viewer.

import { useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { useParams } from "next/navigation";
import ChatPane from "../../../../components/qa/ChatPane";
// PdfViewer loads CLIENT-ONLY (ssr:false): pdf.js 4.x needs Promise.withResolvers,
// which the SSR Node runtime lacks (live 500) — the canvas viewer is browser-only anyway.
const PdfViewer = dynamic(() => import("../../../../components/qa/PdfViewer"), { ssr: false });
import { fetchDocumentDetail } from "../../../../lib/api";
import { useQueryStream } from "../../../../hooks/useQueryStream";

export default function QaWorkspacePage() {
  const params = useParams();
  // Optional route parameter (spec 07: /qa/{documentId?}) — a bare /qa has
  // no document scope; the viewer shows its empty state, chat stays global.
  const documentId = params?.documentId ? parseInt(params.documentId, 10) : null;

  const { messages, streaming, ask, stop } = useQueryStream();
  // SCOPE TOGGLE (the "do B" decision): null = the whole library; the open
  // document's id = scoped answers. Defaults to SCOPED (the opened document)
  // per the user decision — the toggle flips it back to library-wide.
  const [scopedToDocument, setScopedToDocument] = useState(documentId != null);
  const [highlight, setHighlight] = useState(null);
  const [detail, setDetail] = useState(null);

  // Document detail: needed for the table preview card (markdown lives in
  // the detail, not in the SSE evidence provenance).
  useEffect(() => {
    if (!documentId) {
      setDetail(null);
      return undefined;
    }
    let cancelled = false;
    fetchDocumentDetail(documentId)
      .then((data) => {
        if (!cancelled) setDetail(data);
      })
      .catch(() => {
        if (!cancelled) setDetail(null);
      });
    return () => {
      cancelled = true;
    };
  }, [documentId]);

  const handleCite = useCallback(
    (n) => {
      // [n] indexes the LATEST assistant turn's evidence array (1-based).
      // The highlight carries its own PAGE + DOCUMENT (review BLOCKER 1) —
      // citations may point at another document/page than the scoped one,
      // and the viewer must jump (spec 07: click → jump → highlight).
      const latestAssistant = [...messages].reverse().find((turn) => turn.role === "assistant");
      const item = latestAssistant?.evidence?.[n - 1];
      if (!item) return;
      setHighlight({
        bbox: item.bbox ?? null,
        tableId: item.table_id ?? null,
        page: item.page_number ?? 1,
        documentId: item.document_id ?? documentId,
        key: Date.now(),   // re-triggers the flash animation on repeat clicks
      });
    },
    [messages, documentId],
  );

  const highlightedTable =
    highlight?.tableId != null
      ? (detail?.tables || []).find((table) => table.table_id === highlight.tableId) || null
      : null;

  return (
    // relative: the table preview card is absolutely positioned within THIS
    // container (an unpositioned parent would anchor it to <body>).
    // RESPONSIVE (pass 2): <lg stacks — chat above (60vh), viewer below
    // (full width); ≥lg keeps the 52/48 split with fixed viewport height.
    <div className="relative flex flex-col lg:h-[calc(100vh-52px)] lg:flex-row">
      <div className="h-[60vh] lg:h-full lg:w-[52%] lg:shrink-0">
        <ChatPane
          messages={messages}
          streaming={streaming}
          degraded={messages.some((turn) => turn.degraded)}
          scopeDocumentId={scopedToDocument ? documentId : null}
          onScopeChange={setScopedToDocument}
          onAsk={ask}
          onStop={stop}
          onCite={handleCite}
        />
      </div>
      <div className="min-h-[50vh] flex-1 lg:min-h-0">
        <PdfViewer documentId={documentId} highlight={highlight} />
      </div>

      {/* Table citation preview card (v3 panel): table citations carry no
          bbox, so the markdown preview IS their "highlight". */}
      {highlightedTable && (
        <div className="absolute bottom-5 right-5 z-20 w-96 rounded-[10px] border border-[#2a3340] bg-[#1a2029] p-4 shadow-lg">
          <p className="num mb-1 text-xs text-[#9aa7b5]">
            Table #{highlightedTable.table_id} · {highlightedTable.status} ·{" "}
            pages {highlightedTable.page_start}–{highlightedTable.page_end}
          </p>
          <pre className="num max-h-64 overflow-auto whitespace-pre text-xs text-[#e8eef5]">
            {highlightedTable.markdown}
          </pre>
          <button
            type="button"
            className="btn sm mt-2"
            onClick={() => setHighlight(null)}
          >
            Close
          </button>
        </div>
      )}
    </div>
  );
}
