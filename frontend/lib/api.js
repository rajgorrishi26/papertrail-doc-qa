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

// Auth token access lives in lib/auth.js (NIT 10: ALL imports at the top of
// the module — the mid-file import was a review finding).
import { getAccessToken, getRefreshToken } from "./auth";

export class ApiError extends Error {
  constructor(code, message, details, status) {
    super(message);
    this.name = "ApiError";
    this.code = code;          // stable machine string ("invalid_file", "network_error", …)
    this.details = details || null;
    this.status = status;      // HTTP status (0 = network failure)
  }
}

// ONE silent refresh per burst: concurrent 401s share a single refresh call
// (single-flight) — N parallel requests failing at once must not fire N
// refresh attempts. Cleared in `finally` so the next 401 can retry again.
let refreshingPromise = null;

function setStoredTokens(access, refresh) {
  localStorage.setItem("papertrail_access", access);
  localStorage.setItem("papertrail_refresh", refresh);
}

export function clearStoredTokens() {
  localStorage.removeItem("papertrail_access");
  localStorage.removeItem("papertrail_refresh");
}

export async function refreshAccessToken() {
  const refreshToken = localStorage.getItem("papertrail_refresh");
  if (!refreshToken) {
    throw new ApiError("unauthorized", "Not signed in.", 401);
  }
  const response = await fetch(`${API_BASE_URL}/api/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });
  if (!response.ok) {
    // Refresh failed (revoked family, expiry) → session over: clear local
    // state; the caller redirects to /login (spec 07: silent refresh, ONE
    // retry, then redirect).
    clearStoredTokens();
    throw new ApiError("unauthorized", "Session expired — sign in again.", 401);
  }
  const envelope = await response.json();
  setStoredTokens(envelope.data.access_token, envelope.data.refresh_token);
}

async function request(path, options = {}, retried = false) {
  const headers = { ...(options.headers || {}) };
  const token = getAccessToken();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers });
  } catch {
    // fetch only rejects on network-level failures (backend down, CORS block)
    throw new ApiError("network_error", "Cannot reach the PaperTrail API.", null, 0);
  }

  // M1A token policy (spec 07): a 401 gets ONE silent refresh + one retry —
  // except on the TOKEN-ISSUING endpoints themselves (a failed login must
  // stay a failed login, and refreshing with a login's own credentials makes
  // no sense). /api/auth/me PARTICIPATES: an expired access token with a
  // live refresh recovers silently (AuthGate's session check depends on it).
  const TOKEN_ISSUING = ["/api/auth/login", "/api/auth/register", "/api/auth/refresh", "/api/auth/logout"];
  if (
    response.status === 401 &&
    !retried &&
    !TOKEN_ISSUING.some((issuing) => path.startsWith(issuing)) &&
    getRefreshToken()
  ) {
    if (!refreshingPromise) {
      refreshingPromise = refreshAccessToken().finally(() => {
        refreshingPromise = null;
      });
    }
    await refreshingPromise;
    return request(path, options, true);
  }

  let body = null;
  try {
    body = await response.json();
  } catch {
    // empty/non-JSON body — handled by the status checks below
  }

  if (!response.ok) {
    // Session exhausted (refresh failed or no refresh token) → hard redirect.
    if (response.status === 401 && typeof window !== "undefined") {
      clearStoredTokens();
      window.location.assign("/login");
    }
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

// Re-exported so callers have ONE import surface for the auth tokens
// (the implementation lives in lib/auth.js — M1A). refreshAccessToken above
// is ALSO consumed by lib/sse.js (review BLOCKER 1): the SSE reader needs
// the same 401 → one silent refresh → retry policy, and reusing THIS module
// keeps the token policy in one place.
export { getAccessToken, getRefreshToken };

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
