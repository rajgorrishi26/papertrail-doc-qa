// Copies the pdf.js worker out of node_modules into public/ so the browser
// can load it as a static asset.
//
// WHY this approach (the "known fiddly part" of react-pdf + Next): pdf.js
// runs its parsing on a Web Worker; if workerSrc isn't served as a real
// file, react-pdf falls back to fake-worker (main-thread parsing — slow and
// warning-noisy). Webpack-plugin and import.meta.url tricks fight Next's
// build; serving the worker from /public is the boring, reliable option.
// Runs automatically: prebuild (before `next build`) — when the full source
// tree is present. It must NOT run on postinstall: Docker's dependency layer
// installs node_modules BEFORE copying the source, so scripts/ doesn't exist
// yet at that stage and the hook fails with MODULE_NOT_FOUND (live build
// failure — that's why postinstall was removed).
//
// Tolerant on purpose: if pdfjs-dist isn't installed yet (bare checkout),
// exit 0 — prebuild runs again inside the image build with everything present.

const fs = require("fs");
const path = require("path");

const sourceCandidates = [
  path.join(__dirname, "..", "node_modules", "pdfjs-dist", "build", "pdf.worker.min.mjs"),
  path.join(__dirname, "..", "node_modules", "pdfjs-dist", "legacy", "build", "pdf.worker.min.mjs"),
];
const targetDir = path.join(__dirname, "..", "public");
const target = path.join(targetDir, "pdf.worker.min.mjs");

const source = sourceCandidates.find((candidate) => fs.existsSync(candidate));
if (!source) {
  console.warn("copy-pdf-worker: pdfjs-dist worker not found yet — skipping.");
  process.exit(0);
}

fs.mkdirSync(targetDir, { recursive: true });
fs.copyFileSync(source, target);
console.log(`copy-pdf-worker: ${path.basename(source)} → public/`);
