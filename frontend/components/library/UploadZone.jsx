"use client";
// Upload zone (spec 07 Screen 1, v2 look): dashed hairline box, muted copy,
// ONE accent on the browse link. Client-side PDF check mirrors the server's
// magic-byte validation so users get instant feedback; the SERVER remains
// the authority (a renamed .exe is still rejected by the 400 envelope).

import { useCallback, useRef, useState } from "react";
import { ApiError, uploadDocument } from "../../lib/api";

export default function UploadZone({ onUploaded }) {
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
        setMessage({ kind: "success", text: `${file.name} uploaded — processing started.` });
        onUploaded();   // row appears immediately with `queued` (spec 07)
      } catch (err) {
        if (err instanceof ApiError && err.code === "duplicate_document") {
          const existing = err.details && err.details.existing_filename;
          setMessage({
            kind: "error",
            text: existing
              ? `This file is already in your library as ${existing}.`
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
    <div>
      <div
        className="mb-3 rounded border border-dashed border-[#2f353d] p-2.5 text-center text-xs text-[#8b949e]"
        onDragOver={(event) => {
          event.preventDefault();   // without this the browser navigates to the file
        }}
        onDrop={(event) => {
          event.preventDefault();
          upload(event.dataTransfer.files && event.dataTransfer.files[0]);
        }}
      >
        Drag PDFs here or{" "}
        <button
          type="button"
          className="font-medium text-[#d4a72c] hover:underline"
          onClick={() => inputRef.current && inputRef.current.click()}
          disabled={busy}
        >
          browse
        </button>
        {" "}— duplicates are detected automatically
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
      </div>
      {busy && <p className="text-xs text-[#8b949e]">Uploading…</p>}
      {message && (
        <p
          className={`text-xs ${
            message.kind === "error" ? "text-[#c75a5a]" : "text-[#4a9e5c]"
          }`}
        >
          {message.text}
        </p>
      )}
    </div>
  );
}
