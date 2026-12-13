"use client";
// A single chat turn (spec 07 Screen 2): user bubble (right, blue tint),
// assistant bubble (left, panel) with inline citation chips, refusal bubble,
// and the evidence meta line. Pure rendering — state lives in useQueryStream.

import { parseCitations } from "../../lib/citations";

export default function MessageBubble({ turn, onCite }) {
  if (turn.role === "user") {
    // Amber-tinted, right-aligned (polish pass) — the user's own words.
    return (
      <div className="self-end max-w-[88%] rounded-[12px_12px_3px_12px] border border-[#5a4a1a] bg-[#f5b84c1c] px-4 py-2.5 text-[14.5px]">
        {turn.text}
      </div>
    );
  }

  // Assistant turn: meta line (route · degradation · ledger) above the body.
  const metaBits = [];
  if (turn.route) metaBits.push(`route: ${turn.route}`);
  if (turn.degraded) metaBits.push("degraded — keyword-only retrieval");
  if (turn.tokensIn != null) {
    metaBits.push(`${turn.tokensIn}/${turn.tokensOut ?? 0} tokens`);
    if (turn.latencyMs != null) metaBits.push(`${turn.latencyMs}ms`);
  }

  const isRefusal = turn.refused;
  const bodyClass = isRefusal
    ? // RefusalBubble styling lives here via the refusal flag (one bubble
      // type, no separate component tree — the honest state is a message).
      "self-start max-w-[94%] rounded-[3px_12px_12px_12px] border border-[#92650a55] bg-[#2a1d0a55] px-4 py-3.5 text-[14.5px] text-[#fbbf24]"
    : "self-start max-w-[94%] rounded-[3px_12px_12px_12px] border border-[#3a4450] bg-[#222a33] px-4 py-3.5 text-[14.5px] leading-relaxed";

  return (
    <div className={bodyClass}>
      <p className="mb-2 text-xs text-[#9aa7b5]">
        {metaBits.length ? metaBits.join(" · ") : "streaming…"}
      </p>

      {/* Refusals render as plain honest text with NO citation chips.
          NOTE (deferred, review NIT 6): citations' verified flags are not
          rendered yet — that lands with M3-F3's verification polish. */}
      {!isRefusal && turn.text
        ? parseCitations(turn.text).map((segment, index) =>
            segment.type === "cite" ? (
              <button
                key={index}
                type="button"
                className="cite"
                title="Show the cited source in the viewer"
                onClick={() => onCite && onCite(segment.n)}
              >
                [{segment.n}]
              </button>
            ) : (
              <span key={index}>{segment.text}</span>
            ),
          )
        : turn.text}

      {turn.status === "streaming" && !isRefusal && (
        <span className="inline-block h-4 w-2 animate-pulse bg-[#f5b84c] align-middle" />
      )}

      {turn.errorMessage && (
        <p className="mt-2 text-xs text-[#f87171]">{turn.errorMessage}</p>
      )}
    </div>
  );
}
