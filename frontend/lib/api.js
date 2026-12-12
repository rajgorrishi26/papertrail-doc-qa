// THE single fetch wrapper (spec 07 "File structure & rules"): only this
// module touches `fetch` — components render from hooks, hooks call this.
//
// Contract: every JSON endpoint answers in the spec-04 envelope
//   success → {"status": "success", "code", "data"}
//   error   → {"status": "error", "code", "message", "details"}
// This wrapper UNWRAPS it: callers receive `data` directly, and errors are
// thrown as typed ApiError so UI code can switch on `err.code` (e.g.
// duplicate_document) instead of parsing HTTP bodies everywhere.
//
// M1A note: the JWT access token will attach here (single attach point),
// with silent /auth/refresh on 401 and one retry — the envelope shape and
// this function's signature are chosen so that change stays local.

// Build-time note: NEXT_PUBLIC_* values are inlined into the browser bundle
// by Next.js AT BUILD — the docker-compose build arg feeds it (see
// frontend/Dockerfile). A runtime env var can never change this from the
// client; non-localhost deploys set the build arg.
export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export class ApiError extends Error {
  constructor(code, message, details, status) {
    super(message);
    this.name = "ApiError";
    this.code = code;          // stable machine string ("invalid_file", "network_error", …)
    this.details = details || null;
    this.status = status;      // HTTP status (0 = network failure)
  }
}

async function request(path, options) {
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, options);
  } catch {
    // fetch only rejects on network-level failures (backend down, CORS block)
    throw new ApiError("network_error", "Cannot reach the PaperTrail API.", null, 0);
  }

  let body = null;
  try {
    body = await response.json();
  } catch {
    // empty/non-JSON body — handled by the status checks below
  }

  if (!response.ok) {
    const errorBody = body && body.status === "error" ? body : {};
    throw new ApiError(
      errorBody.code || `http_${response.status}`,
      errorBody.message || `Request failed with HTTP ${response.status}.`,
      errorBody.details || null,
      response.status,
    );
  }

  if (body && body.status === "success") {
    return body.data;
  }
  // Defensive: non-envelope JSON (should not happen while spec 04 holds).
  return body;
}

export const api = {
  get(path) {
    return request(path);
  },
  post(path, body) {
    return request(path, {
      method: "POST",
      // FormData sets its own multipart boundary header — never override it.
      headers: body instanceof FormData ? undefined : { "Content-Type": "application/json" },
      body: body instanceof FormData ? body : JSON.stringify(body),
    });
  },
};

// Small named helpers for the endpoints the library screen needs, so call
// sites read like intent instead of URL strings.
export function fetchDocuments() {
  return api.get("/api/documents");
}

export function fetchDocumentDetail(documentId) {
  return api.get(`/api/documents/${documentId}`);
}

export function uploadDocument(file, source) {
  const form = new FormData();
  form.append("file", file);
  if (source) form.append("source", source);
  return api.post("/api/documents", form);
}

export function retryDocument(documentId) {
  return api.post(`/api/documents/${documentId}/retry`);
}

export function fetchHealth() {
  return api.get("/api/health");
}
