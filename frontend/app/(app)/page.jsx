"use client";
// Screen 1 — Document Library (spec 07, design language v3): upload zone +
// row-card list. Client component: uploads and live 3s polling need the
// browser. Data flows ONE way — hooks own fetching (useDocuments), components
// render from props (same discipline as the backend's routes → services → gateway).

import { useCallback, useEffect, useState } from "react";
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

  // Small health line — proves API reach, muted per the design rules.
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
    <div className="mx-auto max-w-5xl px-5 py-5">
      <div className="mb-4 flex items-center justify-between">
        {/* Typography hierarchy (polish pass): the page title leads. */}
        <h1 className="text-[20px] font-semibold">Documents</h1>
        <span className="num text-[13px] text-[#9aa7b5]">
          {loaded
            ? `${documents.length}${needsAttention ? ` · ${needsAttention} need attention` : ""}`
            : ""}
          {health ? ` · API ${health.overall}` : " · API unreachable"}
        </span>
      </div>

      <UploadZone onUploaded={bump} />

      {error && <p className="mb-3 text-sm text-[#f87171]">{error}</p>}

      {loaded && documents.length === 0 && !error && (
        <p className="rounded-[10px] border border-[#2a3340] bg-[#1a2029] p-4 text-sm text-[#9aa7b5]">
          No documents yet — upload a PDF to get started.
        </p>
      )}

      {/* gap-separated row cards (v3: rounded cards, hover lift); the whole
          list scrolls horizontally below the grid minimums — overlap is
          impossible by construction (visual-QA invariant). */}
      <div className="flex flex-col gap-2.5 overflow-x-auto">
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
