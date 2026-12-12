"use client";
// Chat pane (spec 07 Screen 2 left side): route badge + degraded flag, the
// message list, the evidence panel of the latest turn, and the input row
// (send while idle / stop while streaming). State lives in useQueryStream —
// this component renders from props + one local input field.

import { useState } from "react";
import EvidencePanel from "./EvidencePanel";
import MessageBubble from "./MessageBubble";

export default function ChatPane({ messages, streaming, degraded, onAsk, onStop, onCite }) {
  const [draft, setDraft] = useState("");

  const latestAssistant = [...messages].reverse().find((turn) => turn.role === "assistant");

  function submit(event) {
    event.preventDefault();
    if (!draft.trim() || streaming) return;
    onAsk(draft);
    setDraft("");
  }

  return (
    <div className="flex h-full min-w-0 flex-col border-r border-[#2a3340]">
      {/* Header: route badge + degraded flag (spec 07: route badge states). */}
      <div className="flex items-center gap-2.5 border-b border-[#2a3340] px-4 py-3">
        {latestAssistant?.route && (
          <span className="rounded-full bg-[#2a1d42] px-3 py-1 text-xs font-semibold text-[#c084fc]">
            {latestAssistant.route === "table"
              ? "Table lookup"
              : latestAssistant.route === "both"
                ? "Table + text"
                : "Text search"}
          </span>
        )}
        {degraded && (
          <span className="rounded-full bg-[#2a2413] px-3 py-1 text-xs text-[#d4a72c]">
            degraded — keyword only
          </span>
        )}
      </div>

      {/* Messages + evidence: scrollable body; evidence of the latest turn
          sits above the newest bubble ("looking at…" per spec 07). */}
      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {messages.length === 0 && (
          <p className="text-sm text-[#9aa7b5]">
            Ask a question about your documents — every claim arrives with a citation.
          </p>
        )}
        {messages.map((turn, index) => (
          <div key={turn.id} className="flex flex-col gap-3">
            {/* Evidence panel belongs to the latest assistant turn only. */}
            {turn.role === "assistant" && index === messages.length - 1 && (
              <EvidencePanel evidence={turn.evidence} onCite={onCite} />
            )}
            <MessageBubble turn={turn} onCite={onCite} />
          </div>
        ))}
      </div>

      {/* Input row: Enter submits; Stop aborts the stream mid-answer. */}
      <form onSubmit={submit} className="flex gap-2.5 border-t border-[#2a3340] p-3.5">
        <input
          className="input flex-1"
          placeholder="Ask about your documents…"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          disabled={streaming}
        />
        {streaming ? (
          <button type="button" className="btn" onClick={onStop}>
            Stop
          </button>
        ) : (
          <button type="submit" className="btn primary" disabled={!draft.trim()}>
            Ask
          </button>
        )}
      </form>
    </div>
  );
}
