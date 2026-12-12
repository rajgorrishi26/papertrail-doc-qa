"use client";
// Upload zone (spec 07 Screen 1, v3 look): dashed box, amber hover, muted
// copy. Client-side PDF pre-check mirrors the server's magic-byte validation
// so users get instant feedback; the SERVER remains the authority.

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
        className={`mb-4 rounded-[10px] border-2 border-dashed p-5 text-center text-sm text-[#9aa7b5] bg-[#161b22] transition-colors ${
          dragOver ? "border-[#f5b84c]" : "border-[#3a4450] hover:border-[#f5b84c]"
        }`}
        onDragOver={(event) => {
          event.preventDefault();   // without this the browser navigates to the file
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragOver(false);
          upload(event.dataTransfer.files && event.dataTransfer.files[0]);
        }}
      >
        Drag PDFs here or{" "}
        <button
          type="button"
          className="font-semibold text-[#f5b84c] hover:underline"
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
      {busy && <p className="text-sm text-[#9aa7b5]">Uploading…</p>}
      {message && (
        <p
          className={`text-sm ${
            message.kind === "error" ? "text-[#f87171]" : "text-[#4ade80]"
          }`}
        >
          {message.text}
        </p>
      )}
    </div>
  );
}
