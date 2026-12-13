// SSE reader for the ask endpoint (spec 04 SSE contract) — the ONE place
// that parses server-sent events (spec 07 rule: "SSE parsing isolated in
// one utility").
//
// WHY a manual ReadableStream parse instead of EventSource: EventSource is
// GET-only — the ask contract is a POST with a JSON body, and there is no
// way to make EventSource send one. So: fetch + a stream reader, decoding
// frames of "event:"/"data:" lines separated by blank lines.
//
// Contract handled: meta → evidence → delta* → citations → done, with
// `error` replacing deltas before done; done is ALWAYS the last event.
// Abortable via AbortController (the chat's stop button).

import { API_BASE_URL, refreshAccessToken } from "./api";
import { getAccessToken } from "./auth";

// Attach the JWT like every other call (review BLOCKER 1) — a signed-in ask
// without the header is a guaranteed 401.
async function postWithAuth(path, body, signal) {
  return fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${getAccessToken()}`,
    },
    body: JSON.stringify(body),
    signal,
  });
}

export async function streamSse(path, body, onEvent, { signal } = {}) {
  let response = await postWithAuth(path, body, signal);

  // Same ONE-silent-refresh policy as api.request (review BLOCKER 1): an
  // expired access token with a live refresh token recovers transparently;
  // a failed refresh surfaces the real envelope message.
  if (response.status === 401) {
    await refreshAccessToken();
    response = await postWithAuth(path, body, signal);
  }

  // Non-SSE failure (404/409/500 envelopes arrive as JSON before any events).
  if (!response.ok) {
    let message = `Request failed with HTTP ${response.status}.`;
    try {
      const envelope = await response.json();
      // Spec 04 envelope is FLAT: {status, code, message, details}.
      if (envelope && envelope.status === "error") message = envelope.message || message;
    } catch {
      // not JSON — keep the generic message
    }
    throw new Error(message);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    // SSE frames are separated by blank lines — process every complete frame.
    let frameEnd;
    while ((frameEnd = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, frameEnd);
      buffer = buffer.slice(frameEnd + 2);

      let event = "message";
      const dataLines = [];
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) {
          event = line.slice("event:".length).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice("data:".length).trim());
        }
        // other SSE fields (id:, retry:) are unused by our contract
      }
      if (dataLines.length) {
        onEvent(event, dataLines.join("\n"));
      }
    }
  }

  // The stream ended without the fetch throwing — any session failure AFTER
  // events started flows through the error event in the contract; nothing
  // extra to handle here.
}
