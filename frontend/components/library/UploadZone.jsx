"use client";
// Upload zone (spec 07 Screen 1): drag-and-drop + click-to-browse, PDF only.
// Client-side PDF check mirrors the server's magic-byte validation so users
// get instant feedback; the SERVER remains the authority (a renamed .exe is
// still rejected by the 400 envelope).

import { useCallback, useRef, useState } from "react";
import { ApiError, uploadDocument } from "../../lib/api";

export default function UploadZone({ onUploaded }) {
  const [dragOver, setDragOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null); // {kind: "error"|"success", text}
  const inputRef = useRef(null);

  const upload = useCallback(
    async (file) => {
      setMessage(null);
      if (!file) return;
      // Client-side pre-check: instant feedback, server still validates.
      if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") {
        setMessage({ kind: "error", text: "Only PDF files are accepted." });
        return;
      }
      setBusy(true);
      try {
        await uploadDocument(file);
        setMessage({ kind: "success", text: `“${file.name}” uploaded — processing started.` });
        onUploaded();   // card appears immediately with `queued` (spec 07)
      } catch (err) {
        if (err instanceof ApiError && err.code === "duplicate_document") {
          const existing = err.details && err.details.existing_filename;
          setMessage({
            kind: "error",
            text: existing
              ? `This file is already in your library as “${existing}”.`
              : err.message,
          });
        } else {
          // invalid_file (400), network_error, anything else — show the
          // human message the envelope already carries.
          setMessage({ kind: "error", text: err.message });
        }
      } finally {
        setBusy(false);
      }
    },
    [onUploaded],
  );

  return (
    <div
      className={`rounded-lg border-2 border-dashed p-6 text-center transition-colors ${
        dragOver ? "border-blue-500 bg-blue-950/40" : "border-gray-700 bg-gray-900"
      }`}
      onDragOver={(event) => {
        event.preventDefault();
        setDragOver(true);
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        setDragOver(false);
        upload(event.dataTransfer.files && event.dataTransfer.files[0]);
      }}
    >
      <p className="text-gray-300">
        Drag &amp; drop a PDF here, or{" "}
        <button
          type="button"
          className="font-medium text-blue-400 underline hover:text-blue-300"
          onClick={() => inputRef.current && inputRef.current.click()}
          disabled={busy}
        >
          browse
        </button>
      </p>
      <input
        ref={inputRef}
        type="file"
        accept="application/pdf,.pdf"
        className="hidden"
        onChange={(event) => {
          upload(event.target.files && event.target.files[0]);
          event.target.value = "";   // allow re-selecting the same file
        }}
      />
      {busy && <p className="mt-2 text-sm text-gray-400">Uploading…</p>}
      {message && (
        <p
          className={`mt-2 text-sm ${
            message.kind === "error" ? "text-red-400" : "text-green-400"
          }`}
        >
          {message.text}
        </p>
      )}
    </div>
  );
}
