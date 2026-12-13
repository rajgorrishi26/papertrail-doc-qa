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
import { API_BASE_URL, refreshAccessToken } from "../../lib/api";
import { getAccessToken } from "../../lib/auth";

pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";

export default function PdfViewer({ documentId, highlight }) {
  const [pageCount, setPageCount] = useState(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [pagePointWidth, setPagePointWidth] = useState(null);
  const [pagePointHeight, setPagePointHeight] = useState(null);
  const [jumpDraft, setJumpDraft] = useState("");
  const [containerWidth, setContainerWidth] = useState(null);
  const [fileData, setFileData] = useState(null);   // ArrayBuffer (review BLOCKER 2)
  const [fileError, setFileError] = useState(null);
  const containerRef = useRef(null);

  // A citation may cite a DIFFERENT document than the one scoped in the URL —
  // the highlight carries its own documentId and takes precedence.
  const effectiveDocumentId = highlight?.documentId ?? documentId;

  // Fetch the PDF bytes through the AUTHENTICATED path (review BLOCKER 2):
  // react-pdf fetches `file` URLs internally WITHOUT headers, so a plain URL
  // would 401 against the guarded /file endpoint. We fetch with the JWT and
  // hand react-pdf the raw bytes (file={{ data }}). NO token-in-query-param —
  // that leaks into server logs (reviewer-recommended alternative rejected).
  useEffect(() => {
    if (!effectiveDocumentId) {
      setFileData(null);
      setFileError(null);
      return undefined;
    }
    let cancelled = false;
    let createdUrl = null;
    setFileData(null);
    setFileError(null);
    (async () => {
      try {
        // 401 → ONE silent refresh → retry (the same policy as api.request/
        // sse.js): the access token lives only 30 minutes, and this viewer
        // outlives it (live finding — "Failed to load the PDF" after 30 min).
        const authedFetch = async () =>
          fetch(`${API_BASE_URL}/api/documents/${effectiveDocumentId}/file`, {
            headers: { Authorization: `Bearer ${getAccessToken()}` },
          });
        let response = await authedFetch();
        if (response.status === 401) {
          await refreshAccessToken();   // throws → the session is truly over
          response = await authedFetch();
        }
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const buffer = await response.arrayBuffer();
        // Wrap the bytes in a LOCAL BLOB URL (live crash fix): handing pdf.js
        // the raw ArrayBuffer gets it TRANSFERRED (detached) into the worker —
        // any later access throws "Cannot perform Construct on a detached
        // ArrayBuffer". A blob URL needs no auth (it's local memory) and no
        // transfer — pdf.js fetches it like a normal file.
        createdUrl = URL.createObjectURL(new Blob([buffer], { type: "application/pdf" }));
        if (!cancelled) setFileData(createdUrl);
      } catch (err) {
        if (!cancelled) setFileError(`Failed to load the PDF (${err.message}).`);
      }
    })();
    return () => {
      cancelled = true;
      if (createdUrl) URL.revokeObjectURL(createdUrl);   // free the blob memory
    };
  }, [effectiveDocumentId]);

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

  // BUG 1 fix: the input CLAMPS ON CHANGE (typing 9 on a 2-page doc shows 2
  // immediately, not just after Go) — the pill always displays a real page.
  function onJumpChange(event) {
    const raw = event.target.value;
    setJumpDraft(raw);
    const target = parseInt(raw, 10);
    if (!Number.isNaN(target) && target >= 1) {
      setPageNumber(Math.min(target, pageCount ?? target));
    }
  }
  // Keep the pill in sync with external page moves (citation jumps, prev/next).
  useEffect(() => {
    setJumpDraft(String(pageNumber));
  }, [pageNumber]);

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
    // Full height in the split; below lg the wrapper's min-height drives it.
    <div className="flex h-full flex-col border-t border-[#2a3340] bg-[#161b22] lg:border-l lg:border-t-0">
      {/* Viewer bar (BUG 1 restyle): the page jump is a designed pill —
          icon chevrons + "Page [n] of {total}", clamped on change. */}
      <div className="flex items-center justify-between border-b border-[#2a3340] px-4 py-2.5 text-[13px] text-[#9aa7b5]">
        <span>
          {effectiveDocumentId ? `Document #${effectiveDocumentId}` : "No document selected"}
        </span>
        <span className="flex items-center gap-1.5 rounded-full border border-[#3a4450] bg-[#12161c] px-2.5 py-1">
          <button
            type="button"
            className="btn icon"
            style={{ width: 28, height: 28 }}
            onClick={() => setPageNumber((page) => Math.max(1, page - 1))}
            disabled={!pageCount || pageNumber <= 1}
            title="Previous page"
          >
            <svg viewBox="0 0 24 24" className="icon" aria-hidden="true">
              <path d="m15 18-6-6 6-6" />
            </svg>
          </button>
          <span className="flex items-center gap-1">
            Page
            <input
              type="number"
              min={1}
              max={pageCount ?? undefined}
              className="input num w-12 px-1.5 py-0.5 text-center text-xs"
              value={jumpDraft}
              onChange={onJumpChange}
              onBlur={() => setJumpDraft(String(pageNumber))}
              title="Jump to page"
            />
            <span>of {pageCount ?? "?"}</span>
          </span>
          <button
            type="button"
            className="btn icon"
            style={{ width: 28, height: 28 }}
            onClick={() => setPageNumber((page) => Math.min(pageCount ?? 1, page + 1))}
            disabled={!pageCount || pageNumber >= pageCount}
            title="Next page"
          >
            <svg viewBox="0 0 24 24" className="icon" aria-hidden="true">
              <path d="m9 18 6-6-6-6" />
            </svg>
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

            {!fileData && !fileError && (
              <p className="p-4 text-sm text-[#9aa7b5]">Loading document…</p>
            )}

            <Document
              // BINARY data path (review BLOCKER 2): the bytes were fetched
              // through the authenticated route above — react-pdf accepts
              // { data } typed-array/ArrayBuffer sources directly, so the
              // JWT never has to ride in a URL.
              file={fileData ? { data: fileData } : null}
              onLoadSuccess={(pdf) => setPageCount(pdf.numPages)}
              error={<p className="p-4 text-sm text-[#f87171]">{fileError || "Failed to load the PDF."}</p>}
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
