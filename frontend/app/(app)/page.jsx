"use client";
// Screen 1 — Document Library (spec 07, design language v2): upload line +
// compact row list. Client component: uploads and live 3s polling need the
// browser. Data flows ONE way — hooks own fetching (useDocuments), components
// render from props (same discipline as the backend's routes → services → gateway).

import { useCallback, useEffect, useState } from "react";
// NOTE: app/(app)/ is a route group — it adds a path-depth level, so project
// folders are TWO levels up from this file (../../), even though the URL
// stays "/" (route groups don't affect the address).
import DocumentCard from "../../components/library/DocumentCard";
import UploadZone from "../../components/library/UploadZone";
import { useDocuments } from "../../hooks/useDocuments";
import { fetchHealth, retryDocument } from "../../lib/api";

export default function LibraryPage() {
  const { documents, error, loaded, refresh } = useDocuments();
  // `dataVersion` bumps whenever something mutates (upload/retry) — open
  // detail panels re-fetch so their page statuses follow the live pipeline.
  const [dataVersion, setDataVersion] = useState(0);
  const [health, setHealth] = useState(null);
  const [retryingId, setRetryingId] = useState(null);

  // Small health line (kept from M0 — proves API reach, muted per v2).
  useEffect(() => {
    fetchHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, []);

  const bump = useCallback(() => {
    setDataVersion((version) => version + 1);
    refresh();
  }, [refresh]);

  const handleRetry = async (doc) => {
    setRetryingId(doc.id);
    try {
      await retryDocument(doc.id);
      await refresh();
      setDataVersion((version) => version + 1);
    } finally {
      setRetryingId(null);
    }
  };

  const needsAttention = documents.filter(
    (doc) => doc.status === "failed" || doc.status === "partial" || (doc.warning_count ?? 0) > 0,
  ).length;

  return (
    <div className="mx-auto max-w-4xl py-4">
      <div className="mb-2.5 flex items-center justify-between">
        <h1 className="text-[13px] font-semibold">Documents</h1>
        <span className="num text-[12px] text-[#8b949e]">
          {loaded
            ? `${documents.length}${needsAttention ? ` · ${needsAttention} need attention` : ""}`
            : ""}
          {health ? ` · API ${health.overall}` : " · API unreachable"}
        </span>
      </div>

      <UploadZone onUploaded={bump} />

      {error && <p className="mb-2 text-xs text-[#c75a5a]">{error}</p>}

      {loaded && documents.length === 0 && !error && (
        <p className="rounded border border-[#262b31] bg-[#16191d] p-3 text-xs text-[#8b949e]">
          No documents yet — upload a PDF to get started.
        </p>
      )}

      {/* overflow-x-auto: below the flexible columns' minmax() minimums the
          rows scroll horizontally instead of letting cells overlap (visual-QA
          invariant: nothing may ever overlap). */}
      <div className="overflow-x-auto rounded border border-[#262b31]">
        {documents.map((doc) => (
          <DocumentCard
            key={doc.id}
            document={doc}
            onRetry={handleRetry}
            retrying={retryingId === doc.id}
            version={dataVersion}
          />
        ))}
      </div>
    </div>
  );
}
