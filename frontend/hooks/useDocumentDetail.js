"use client";
// One document's detail state (spec 07 "components render from hooks"):
// fetches on mount / on version bump, with the unmount-race guard so a
// closed panel never sets state after the fact.

import { useEffect, useState } from "react";
import { fetchDocumentDetail } from "../lib/api";

export function useDocumentDetail(documentId, version = 0) {
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState(null);

  // Re-fetch when the panel opens (or version bumps, e.g. after a retry).
  useEffect(() => {
    let cancelled = false;
    setError(null);
    fetchDocumentDetail(documentId)
      .then((data) => {
        if (!cancelled) setDetail(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [documentId, version]);

  return { detail, error };
}
