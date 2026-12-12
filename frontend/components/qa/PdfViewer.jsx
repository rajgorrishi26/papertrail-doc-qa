"use client";
// PDF viewer (spec 07 Screen 2 right side): react-pdf render of the original
// PDF + the highlight overlay that makes citations land visually.
//
// Citation-click flow (review BLOCKER 1): the highlight carries its OWN
// page + documentId (from the cited evidence item) — the viewer JUMPS to
// that page, renders THAT document's file, and gates both overlays to the
// highlighted page (a page-12 flash on page 1 was actively misleading).
//
// react-pdf worker setup (the "known fiddly part"): pdf.js parses pages on a
// Web Worker pointed at workerSrc. We serve the worker as a STATIC file from
// /public (scripts/copy-pdf-worker.js copies it from node_modules at
// install/build time) — webpack-plugin and import.meta.url tricks fight
// Next's build; a static file is boring and reliable.
//
// bbox → pixel math (WHY): extraction stores {x, y, w, h} in TOP-LEFT PDF
// POINTS (Docling bboxes were converted at extraction — see
// process_page._bbox_to_xywh). PDF points ≠ canvas pixels: react-pdf renders
// at a scale factor = renderedWidth / pageWidthInPts. The overlay divides
// each bbox edge by the page's point dimensions and multiplies by the
// rendered size, clamped to the page bounds (review NIT 7), so the same
// coordinates land correctly at ANY zoom. Table citations carry no bbox
// (extraction stores none for tables) — they flash the WHOLE page instead,
// and the parent shows the table preview card.

import { useEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import { API_BASE_URL } from "../../lib/api";

pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";

export default function PdfViewer({ documentId, highlight }) {
  const [pageCount, setPageCount] = useState(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [pagePointWidth, setPagePointWidth] = useState(null);
  const [pagePointHeight, setPagePointHeight] = useState(null);
  const [jumpDraft, setJumpDraft] = useState("");
  const [containerWidth, setContainerWidth] = useState(null);
  const containerRef = useRef(null);

  // A citation may cite a DIFFERENT document than the one scoped in the URL —
  // the highlight carries its own documentId and takes precedence.
  const effectiveDocumentId = highlight?.documentId ?? documentId;

  // Reset whenever the rendered document changes.
  useEffect(() => {
    setPageNumber(1);
    setPageCount(null);
    setPagePointWidth(null);
    setPagePointHeight(null);
  }, [effectiveDocumentId]);

  // Citation jump (review BLOCKER 1): the highlight carries the cited page —
  // move the viewer there; the gated overlays below render only on it.
  useEffect(() => {
    if (highlight?.page) setPageNumber(highlight.page);
  }, [highlight]);

  // Track the container width so the rendered page (and overlay) re-scale
  // with the pane — the overlay uses ratios, so it follows automatically.
  useEffect(() => {
    function updateWidth() {
      if (containerRef.current) setContainerWidth(containerRef.current.clientWidth);
    }
    updateWidth();
    window.addEventListener("resize", updateWidth);
    return () => window.removeEventListener("resize", updateWidth);
  }, []);

  function applyJump() {
    const target = parseInt(jumpDraft, 10);
    if (Number.isNaN(target)) return;
    const clamped = Math.max(1, Math.min(target, pageCount ?? target));
    setPageNumber(clamped);
    setJumpDraft("");
  }

  const fileUrl = effectiveDocumentId
    ? `${API_BASE_URL}/api/documents/${effectiveDocumentId}/file`
    : null;
  const renderWidth = containerWidth ? Math.min(containerWidth - 40, 720) : 620;
  // scale = rendered pixels per PDF point (the invariant behind the overlay).
  const scale = pagePointWidth ? renderWidth / pagePointWidth : null;
  const renderedHeight = pagePointHeight ? pagePointHeight * scale : null;

  // Overlays render ONLY on the highlighted page of the highlighted document
  // (review BLOCKER 1) and re-flash on repeat clicks via key={highlight.key}
  // (review NIT 3 — a fresh React key restarts the CSS animation).
  const overlayActive =
    highlight && effectiveDocumentId === highlight.documentId && pageNumber === highlight.page;
  let overlayStyle = null;
  if (overlayActive && highlight.bbox && scale != null && renderedHeight != null) {
    // Clamp to page bounds (review NIT 7): extraction coordinates may touch
    // or slightly exceed the page edge — the box must never spill outside.
    const left = Math.max(0, highlight.bbox.x * scale);
    const top = Math.max(0, highlight.bbox.y * scale);
    const width = Math.min(highlight.bbox.w * scale, renderWidth - left);
    const height = Math.min(highlight.bbox.h * scale, renderedHeight - top);
    overlayStyle = { left, top, width, height };
  }

  return (
    <div className="flex h-full flex-col border-l border-[#2a3340] bg-[#161b22]">
      {/* Viewer bar: prev / indicator / jump-to-page input / next (spec 07). */}
      <div className="num flex items-center justify-between border-b border-[#2a3340] px-4 py-2.5 text-[13px] text-[#9aa7b5]">
        <span>
          {effectiveDocumentId ? `Document #${effectiveDocumentId}` : "No document selected"}
        </span>
        <span className="flex items-center gap-2">
          <button
            type="button"
            className="btn sm"
            onClick={() => setPageNumber((page) => Math.max(1, page - 1))}
            disabled={!pageCount || pageNumber <= 1}
          >
            Prev
          </button>
          <span>
            {pageNumber}
            {pageCount ? ` / ${pageCount}` : ""}
          </span>
          <input
            type="number"
            min={1}
            max={pageCount ?? undefined}
            className="input num w-16 px-2 py-1 text-xs"
            placeholder="page"
            value={jumpDraft}
            onChange={(event) => setJumpDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") applyJump();
            }}
          />
          <button type="button" className="btn sm" onClick={applyJump} disabled={!pageCount}>
            Go
          </button>
          <button
            type="button"
            className="btn sm"
            onClick={() => setPageNumber((page) => Math.min(pageCount ?? 1, page + 1))}
            disabled={!pageCount || pageNumber >= pageCount}
          >
            Next
          </button>
        </span>
      </div>

      <div ref={containerRef} className="flex-1 overflow-y-auto p-4">
        {!effectiveDocumentId ? (
          <p className="p-4 text-sm text-[#9aa7b5]">
            Ask a question from the library, or open this workspace from a document row.
          </p>
        ) : (
          <div className="relative mx-auto" style={{ width: renderWidth }}>
            {/* Highlight overlay sits UNDER the canvas (z-index), absolutely
                positioned inside the same wrapper — one coordinate space. */}
            {overlayActive && overlayStyle && highlight.bbox && (
              <div
                key={highlight.key}
                className="hl-flash pointer-events-none absolute z-10 rounded"
                style={overlayStyle}
              />
            )}
            {overlayActive && highlight.tableId != null && (
              // Table citations have no bbox → flash the WHOLE page outline.
              <div
                key={highlight.key}
                className="hl-flash pointer-events-none absolute inset-0 z-10"
              />
            )}

            <Document
              file={fileUrl}
              onLoadSuccess={(pdf) => setPageCount(pdf.numPages)}
              loading={<p className="p-4 text-sm text-[#9aa7b5]">Loading document…</p>}
              error={<p className="p-4 text-sm text-[#f87171]">Failed to load the PDF.</p>}
            >
              <Page
                pageNumber={pageNumber}
                width={renderWidth}
                onLoadSuccess={(page) => {
                  setPagePointWidth(page.width);
                  setPagePointHeight(page.height);
                }}
                loading={<p className="p-4 text-sm text-[#9aa7b5]">Rendering page…</p>}
              />
            </Document>
          </div>
        )}
      </div>
    </div>
  );
}
