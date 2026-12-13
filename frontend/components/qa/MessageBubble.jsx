"use client";
// A single chat turn (spec 07 Screen 2): user bubble (right, blue tint),
// assistant bubble (left, panel) with inline citation chips, refusal bubble,
// and the evidence meta line. Pure rendering — state lives in useQueryStream.

import { parseCitations } from "../../lib/citations";

// Citation chip with the VERIFIED state (M3-F3 partial — spec 09's line:
// "verification pass drops/repairs unverifiable claims"; the deep semantic
// verifier stays out of scope): green ✓ tint when verified, amber ⚠-style
// tint when not (icons are stroke SVGs — no emoji, v3 rule).
function CitationChip({ n, verified, onClick }) {
  const state = verified === undefined ? "unknown" : verified ? "verified" : "unverified";
  const classes =
    state === "verified"
      ? "cite cite-verified"
      : state === "unverified"
        ? "cite cite-unverified"
        : "cite";
  const tooltip =
    state === "verified"
      ? "Verified against the cited source"
      : state === "unverified"
        ? "Could not be verified against the cited source"
        : "Show the cited source in the viewer";
  return (
    <button type="button" className={classes} title={tooltip} onClick={onClick}>
      {state === "verified" && (
        <svg viewBox="0 0 24 24" className="icon" style={{ width: 12, height: 12 }} aria-hidden="true">
          <path d="M20 6 9 17l-5-5" />
        </svg>
      )}
      {state === "unverified" && (
        <svg viewBox="0 0 24 24" className="icon" style={{ width: 12, height: 12 }} aria-hidden="true">
          <circle cx="12" cy="12" r="10" />
          <path d="M12 8v4" />
          <path d="M12 16h.01" />
        </svg>
      )}
      [{n}]
    </button>
  );
}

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
          The citation chips below carry the VERIFIED state from the SSE
          citations event (M3-F3 partial — the deep semantic verifier is out
          of scope; see CitationChip above). */}
      {!isRefusal && turn.text
        ? parseCitations(turn.text).map((segment, index) =>
            segment.type === "cite" ? (
              <CitationChip
                key={index}
                n={segment.n}
                // Resolve by MARKER (review SF1): citation records are built
                // by marker occurrence — indices misalign on non-contiguous
                // markers ("[1] [4]" → records at array slots 0-1). The
                // marker travels on every record (SSE + history).
                verified={turn.citations?.find((c) => c.marker === segment.n)?.verified}
                onClick={() => onCite && onCite(segment.n)}
              />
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
