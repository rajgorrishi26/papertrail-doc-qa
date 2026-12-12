// Copies the pdf.js worker out of node_modules into public/ so the browser
// can load it as a static asset.
//
// WHY this approach (the "known fiddly part" of react-pdf + Next): pdf.js
// runs its parsing on a Web Worker; if workerSrc isn't served as a real
// file, react-pdf falls back to fake-worker (main-thread parsing — slow and
// warning-noisy). Webpack-plugin and import.meta.url tricks fight Next's
// build; serving the worker from /public is the boring, reliable option.
// Runs automatically: postinstall (after npm install in the Docker image)
// and prebuild (before `next build`), so the file is always fresh.
//
// Tolerant on purpose: if pdfjs-dist isn't installed yet (bare checkout),
// exit 0 — the postinstall of react-pdf itself will have placed the file,
// and npm invokes this script in an order we can't fully control.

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
