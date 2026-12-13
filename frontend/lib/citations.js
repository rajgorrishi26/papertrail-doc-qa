// Citation-marker parsing (spec 07: lib/citations.js). Turns an answer text
// into render segments: plain text runs + {cite: n} chip positions. The raw
// text is KEPT alongside the segments (verifier parity — the backend's
// verification runs on the raw string, so the UI must not transform it).

const CITATION_RE = /\[(\d+)\]/g;

export function parseCitations(text) {
  const segments = [];
  let last = 0;
  for (const match of text.matchAll(CITATION_RE)) {
    if (match.index > last) {
      segments.push({ type: "text", text: text.slice(last, match.index) });
    }
    segments.push({ type: "cite", n: parseInt(match[1], 10) });
    last = match.index + match[0].length;
  }
  if (last < text.length) {
    segments.push({ type: "text", text: text.slice(last) });
  }
  return segments;
}
