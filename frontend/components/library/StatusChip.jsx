// Shared status indicator — design language v2: a small colored DOT + muted
// text (spec v2: status colors ONLY here, muted tones, ≤ 1 colored element
// per row). Small and dumb: reads a document list-row, renders the right dot.

const STATUS_LABELS = {
  ready: "Ready",
  partial: "Partial",
  failed: "Failed",
  queued: "Queued",
  processing: "Processing",   // gains "x/y" while total pages are known
  // A PAUSE, not an error (never red) — the budget circuit breaker pauses
  // the document; it resumes only when the USER presses Retry (no auto-resume).
  rate_limited: "Rate limited — paused (manual resume)",
};

export default function StatusChip({ document: doc }) {
  const label =
    doc.status === "processing" && doc.pages_total
      ? `Processing ${doc.pages_done ?? 0}/${doc.pages_total}`
      : STATUS_LABELS[doc.status] || doc.status;
  return (
    <span className={`st ${doc.status} num`}>{label}</span>
  );
}
