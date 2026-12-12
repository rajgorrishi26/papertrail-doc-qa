"use client";
// Document-list state + smart polling (spec 07 Screen 1).
//
// Polling rule: refresh every 3s ONLY while at least one document is
// queued/processing — an idle library must not hammer the API. The effect
// re-arms itself from the `documents` state: a poll that transitions the
// last busy document to a terminal status tears the interval down, and a
// newly-uploaded one spins it back up.

import { useCallback, useEffect, useState } from "react";
import { fetchDocuments } from "../lib/api";

const POLL_INTERVAL_MS = 3000;
const ACTIVE_STATUSES = new Set(["queued", "processing"]);

export function useDocuments() {
  const [documents, setDocuments] = useState([]);
  const [error, setError] = useState(null);   // last fetch error message (null = healthy)
  const [loaded, setLoaded] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const data = await fetchDocuments();
      setDocuments(Array.isArray(data) ? data : []);
      setError(null);
    } catch (err) {
      // Keep the last successful list on screen; surface the failure quietly.
      setError(err.message);
    } finally {
      setLoaded(true);
    }
  }, []);

  // Initial load.
  useEffect(() => {
    refresh();
  }, [refresh]);

  // 3s polling only while work is in flight (spec 07). The interval re-arms
  // from `documents` state: 3s AFTER each response lands — no overlapping
  // requests; that's deliberate, don't "fix".
  useEffect(() => {
    const anyBusy = documents.some((doc) => ACTIVE_STATUSES.has(doc.status));
    if (!anyBusy) {
      return undefined;   // idle — no timer at all
    }
    const timer = setInterval(refresh, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [documents, refresh]);

  return { documents, error, loaded, refresh };
}
