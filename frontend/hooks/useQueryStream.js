"use client";
// The ask-flow state machine (spec 07 hooks/useQueryStream): consumes the
// SSE event order (meta → evidence → delta* → citations → done, error
// replaces deltas) and exposes a simple message list for the chat UI.
//
// Turn model: every ask() appends a user turn + an assistant turn, then
// mutates the assistant turn as events land. An aborted/errored stream
// marks the turn done with whatever accumulated — nothing is dropped.

import { useCallback, useRef, useState } from "react";
import { streamSse } from "../lib/sse";

let nextTurnId = 1;

export function useQueryStream() {
  const [messages, setMessages] = useState([]);
  const [streaming, setStreaming] = useState(false);
  const abortRef = useRef(null);   // AbortController for the stop button

  const patchLastTurn = useCallback((patch) => {
    setMessages((current) => {
      if (current.length === 0) return current;
      const updated = current.slice();
      updated[updated.length - 1] = { ...updated[updated.length - 1], ...patch };
      return updated;
    });
  }, []);

  const stop = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();   // the stream handler's catch marks the turn done
      abortRef.current = null;
    }
  }, []);

  const ask = useCallback(
    async (question, documentId = null) => {
      const trimmed = question.trim();
      if (!trimmed || streaming) return;

      const userTurnId = nextTurnId++;
      const assistantTurnId = nextTurnId++;
      setMessages((current) => [
        ...current,
        { id: userTurnId, role: "user", text: trimmed },
        {
          id: assistantTurnId,
          role: "assistant",
          text: "",
          evidence: [],
          route: null,
          degraded: false,
          // Scope echo (the "do B" decision): what this answer drew from.
          scopedTo: documentId,
          refused: false,
          citations: [],
          status: "streaming",
        },
      ]);
      setStreaming(true);

      const controller = new AbortController();
      abortRef.current = controller;

      const handleEvent = (event, data) => {
        let payload = null;
        try {
          payload = JSON.parse(data);
        } catch {
          return;   // malformed frame — ignore, the done/error event still lands
        }
        switch (event) {
          case "meta":
            patchLastTurn({ route: payload.route, degraded: !!payload.degraded });
            break;
          case "evidence":
            patchLastTurn({ evidence: payload || [] });
            break;
          case "delta":
            setMessages((current) => {
              const updated = current.slice();
              const last = updated[updated.length - 1];
              updated[updated.length - 1] = { ...last, text: last.text + (payload.text || "") };
              return updated;
            });
            break;
          case "citations":
            patchLastTurn({ citations: payload || [] });
            break;
          case "error":
            patchLastTurn({ errorMessage: payload?.message || "Something went wrong.", status: "done" });
            break;
          case "done":
            patchLastTurn({
              refused: !!payload.refused,
              tokensIn: payload.tokens_in,
              tokensOut: payload.tokens_out,
              latencyMs: payload.latency_ms,
              status: "done",
            });
            break;
          default:
            break;   // unknown event — the contract is versioned server-side
        }
      };

      try {
        // The contract's LAST event is always `done` — after the stream ends
        // cleanly, anything still 'streaming' was cut by abort/network, so
        // close it out honestly (partial answer + done status, no spinner).
        // Scope rides in the ask body (the "do B" decision): documentId =
        // scoped to that document; null = the whole library.
        await streamSse(
          "/api/queries",
          { question: trimmed, ...(documentId ? { document_id: documentId } : {}) },
          handleEvent,
          { signal: controller.signal },
        );
        setMessages((current) => {
          const updated = current.slice();
          const last = updated[updated.length - 1];
          if (last && last.role === "assistant" && last.status === "streaming") {
            updated[updated.length - 1] = { ...last, status: "done" };
          }
          return updated;
        });
      } catch (err) {
        if (err.name === "AbortError") {
          patchLastTurn({ status: "done", errorMessage: "Stopped." });
        } else {
          patchLastTurn({ status: "done", errorMessage: err.message });
        }
      } finally {
        abortRef.current = null;
        setStreaming(false);
      }
    },
    [patchLastTurn, streaming],
  );

  return { messages, streaming, ask, stop };
}
