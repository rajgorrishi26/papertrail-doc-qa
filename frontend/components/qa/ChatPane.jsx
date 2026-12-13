"use client";
// Chat pane (spec 07 Screen 2 left side, polish pass): route badge + degraded
// flag, the message list with the COLLAPSIBLE evidence panel of the latest
// turn, and the input row (send while idle / stop while streaming). State
// lives in useQueryStream — this component renders from props + local input.

import { useState } from "react";
import EvidencePanel from "./EvidencePanel";
import MessageBubble from "./MessageBubble";

export default function ChatPane({
  messages,
  streaming,
  degraded,
  scopeDocumentId,
  onScopeChange,
  onAsk,
  onStop,
  onCite,
}) {
  const [draft, setDraft] = useState("");
  // Evidence section open/closed — persists across turns in one session
  // (collapsible per the polish pass; default open so the "looking at…"
  // state stays visible on first use).
  const [evidenceOpen, setEvidenceOpen] = useState(true);

  const latestAssistant = [...messages].reverse().find((turn) => turn.role === "assistant");

  function submit(event) {
    event.preventDefault();
    if (!draft.trim() || streaming) return;
    onAsk(draft, scopeDocumentId);
    setDraft("");
  }

  return (
    // Full height inside its wrapper; the responsive pass moves the divider
    // from a right border (desktop split) to a bottom border (stacked).
    <div className="flex h-full min-w-0 flex-col border-b border-[#2a3340] lg:border-b-0 lg:border-r">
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

      {/* Messages + evidence: scrollable body; the collapsible evidence panel
          belongs to the latest assistant turn only. */}
      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {messages.length === 0 && (
          <p className="text-sm text-[#9aa7b5]">
            Ask a question about your documents — every claim arrives with a citation.
          </p>
        )}
        {messages.map((turn, index) => (
          <div key={turn.id} className="flex flex-col gap-3">
            {turn.role === "assistant" && index === messages.length - 1 && (
              <EvidencePanel
                evidence={turn.evidence}
                onCite={onCite}
                open={evidenceOpen}
                onToggle={() => setEvidenceOpen((open) => !open)}
              />
            )}
            <MessageBubble turn={turn} onCite={onCite} />
          </div>
        ))}
      </div>

      {/* Input row: the SCOPE TOGGLE (the "do B" decision — default scoped
          to the open document) + the plain-language hint + Ask/Stop. */}
      <form onSubmit={submit} className="border-t border-[#2a3340] p-3.5">
        <div className="mb-2.5 flex items-center justify-between gap-2.5">
          <div className="flex items-center gap-1 rounded-full border border-[#3a4450] bg-[#12161c] p-0.5">
            <button
              type="button"
              className={`rounded-full px-3 py-1 text-xs font-semibold transition-colors ${
                scopeDocumentId
                  ? "bg-[#f5b84c] text-[#1a1408]"
                  : "text-[#9aa7b5] hover:text-[#e8eef5]"
              }`}
              onClick={() => onScopeChange(true)}
            >
              This document
            </button>
            <button
              type="button"
              className={`rounded-full px-3 py-1 text-xs font-semibold transition-colors ${
                scopeDocumentId
                  ? "text-[#9aa7b5] hover:text-[#e8eef5]"
                  : "bg-[#f5b84c] text-[#1a1408]"
              }`}
              onClick={() => onScopeChange(false)}
            >
              All documents
            </button>
          </div>
          <span className="text-xs text-[#9aa7b5]">
            {scopeDocumentId
              ? "Answers come from this document"
              : "Answers come from all your documents"}
          </span>
        </div>
        <div className="flex gap-2.5">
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
        </div>
      </form>
    </div>
  );
}
