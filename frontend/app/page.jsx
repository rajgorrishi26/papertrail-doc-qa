// M0 placeholder page — proves the frontend container can reach the backend
// container across the compose network (server-side fetch to BACKEND_URL).
// Real screens arrive in M4/M5 per docs/spec/07-frontend-spec.md.

async function getHealth() {
  // BACKEND_URL is set by docker-compose (http://backend:8000 — service name).
  // /api/health answers in the spec-04 envelope — the report lives in
  // `data` ({db, redis, overall}).
  const base = process.env.BACKEND_URL || "http://backend:8000";
  try {
    const response = await fetch(`${base}/api/health`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const envelope = await response.json();
    return envelope.data;
  } catch {
    // Backend not reachable yet (e.g., still starting) — show a friendly state.
    return null;
  }
}

// Stopgap for M1: prove the documents API is wired. PRE-AUTH STOPGAP —
// M1A's JWT guard will reject this unauthenticated fetch; replace at M1A/M4.
// The real Document Library UI replaces this in M4 (docs/spec/07-frontend-spec.md).
// NOTE: /api/documents now answers in the spec-04 envelope — the array
// lives under `data` ({"status": "success", "code", "data": [...]}).
async function getDocumentCount() {
  const base = process.env.BACKEND_URL || "http://backend:8000";
  try {
    const response = await fetch(`${base}/api/documents`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const envelope = await response.json();
    return envelope.data.length;
  } catch {
    return null;
  }
}

export default async function HomePage() {
  const health = await getHealth();
  const documentCount = await getDocumentCount();

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <h1 className="text-2xl font-bold">PaperTrail — M0 skeleton</h1>

      <div className="rounded-lg border border-gray-800 bg-gray-900 p-4">
        <p className="font-semibold">Backend health</p>
        {health ? (
          <p className={`mt-1 ${health.overall === "ok" ? "text-green-400" : "text-amber-400"}`}>
            {health.overall === "ok" ? "✅" : "⚠️"} overall: {health.overall} · db: {health.db} ·
            redis: {health.redis}
          </p>
        ) : (
          <p className="mt-1 text-amber-400">
            ⏳ backend unreachable (is `docker compose up` finished?)
          </p>
        )}
      </div>

      <div className="rounded-lg border border-gray-800 bg-gray-900 p-4">
        <p className="font-semibold">Documents</p>
        {documentCount === null ? (
          <p className="mt-1 text-amber-400">⏳ documents API unreachable</p>
        ) : (
          <p className="mt-1 text-gray-200">{documentCount} in the library</p>
        )}
      </div>

      <p className="text-sm text-gray-400">
        Next up: Document Library (M4) · Q&amp;A workspace (M5) · per
        docs/spec/09-milestones.md
      </p>
    </div>
  );
}
