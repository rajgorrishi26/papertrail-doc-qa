"use client";
// Screen 1 — Document Library (spec 07): upload zone + document grid.
// Client component: uploads and live 3s polling need the browser. Data flows
// ONE way — hooks own fetching (useDocuments), components render from props
// (same discipline as the backend's routes → services → gateway).

import { useCallback, useEffect, useState } from "react";
import DocumentCard from "../components/library/DocumentCard";
import UploadZone from "../components/library/UploadZone";
import { useDocuments } from "../hooks/useDocuments";
import { fetchHealth, retryDocument } from "../lib/api";

export default function LibraryPage() {
  const { documents, error, loaded, refresh } = useDocuments();
  // `dataVersion` bumps whenever something mutates (upload/retry) — open
  // detail panels re-fetch so their page statuses follow the live pipeline.
  const [dataVersion, setDataVersion] = useState(0);
  const [health, setHealth] = useState(null);
  const [retryingId, setRetryingId] = useState(null);

  // Small health line (kept from the M0 placeholder — proves API reach).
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

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold">Document Library</h1>
        {health ? (
          <span className={health.overall === "ok" ? "text-xs text-green-500" : "text-xs text-amber-500"}>
            API {health.overall} · db {health.db} · redis {health.redis}
          </span>
        ) : (
          <span className="text-xs text-gray-600">API unreachable</span>
        )}
      </div>

      <UploadZone onUploaded={bump} />

      {error && (
        <p className="rounded bg-red-950 p-3 text-sm text-red-300">{error}</p>
      )}

      {loaded && documents.length === 0 && !error && (
        <p className="text-sm text-gray-500">
          No documents yet — upload a PDF to get started.
        </p>
      )}

      <div className="space-y-3">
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
