// Shared status chip — color map per spec 07 design rules:
// green ready · amber partial · red failed · gray queued · blue processing.
// Small and dumb: reads a document list-row, renders the right chip.

const STATUS_STYLES = {
  ready: "bg-green-900 text-green-300",
  partial: "bg-amber-900 text-amber-300",
  failed: "bg-red-900 text-red-300",
  queued: "bg-gray-800 text-gray-300",
  processing: "bg-blue-900 text-blue-300",
};

export default function StatusChip({ document: doc }) {
  const style = STATUS_STYLES[doc.status] || STATUS_STYLES.queued;
  const label =
    doc.status === "processing" && doc.pages_total
      ? `Processing ${doc.pages_done ?? 0}/${doc.pages_total}`
      : doc.status.charAt(0).toUpperCase() + doc.status.slice(1);
  return (
    <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${style}`}>
      {label}
    </span>
  );
}
