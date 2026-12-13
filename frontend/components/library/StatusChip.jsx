// Shared status indicator — design language v3: TINTED BADGE PILLS, visible
// at a glance. Small and dumb: reads a document list-row, renders the right
// pill. The pill truncates inside its column (responsive pass: badges are
// constrained by min-width:0 cells — they ellipsize, never bleed).

const STATUS_CLASSES = {
  ready: "b-ready",
  processing: "b-processing",
  partial: "b-partial",
  failed: "b-failed",
  queued: "b-queued",
  rate_limited: "b-rate_limited",   // budget breaker pause — amber, never red
};

const STATUS_LABELS = {
  ready: "Ready",
  partial: "Partial",
  failed: "Failed",
  queued: "Queued",
  processing: "Processing",   // gains "x/y" while total pages are known
  // NO auto-resume (beat removed, commit 62a3660) — the user's manual Retry
  // is the kick. SHORT label by design (responsive pass): the pause detail
  // lives in the Details panel; a long label bled into the neighbor column.
  rate_limited: "Rate limited",
};

export default function StatusChip({ document: doc }) {
  const label =
    doc.status === "processing" && doc.pages_total
      ? `Processing ${doc.pages_done ?? 0}/${doc.pages_total}`
      : STATUS_LABELS[doc.status] || doc.status;
  const badgeClass = STATUS_CLASSES[doc.status] || "b-queued";
  return (
    <span className={`badge ${badgeClass} num max-w-full truncate`}>{label}</span>
  );
}
