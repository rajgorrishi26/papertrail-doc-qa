// Frontend auth token store + raw calls (M1A).
//
// Storage model (spec 07 "lib/api.js" rule): the access token + refresh
// token live in localStorage under PaperTrail-namespaced keys; lib/api.js
// attaches the access token and owns the 401 → one silent refresh → retry
// → /login policy. This module holds the KEYS and the raw auth calls so
// both api.js and the login screen share them.
//
// NOTE: localStorage is XSS-readable — acceptable for this local app; the
// hardening path (httpOnly cookies) is a deployment concern, not an M1A one.

import { API_BASE_URL } from "./api";

const ACCESS_KEY = "papertrail_access";
const REFRESH_KEY = "papertrail_refresh";

export function getAccessToken() {
  return typeof window === "undefined" ? null : localStorage.getItem(ACCESS_KEY);
}

export function getRefreshToken() {
  return typeof window === "undefined" ? null : localStorage.getItem(REFRESH_KEY);
}

export function setTokens(access, refresh) {
  localStorage.setItem(ACCESS_KEY, access);
  localStorage.setItem(REFRESH_KEY, refresh);
}

export function clearTokens() {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

// Raw auth calls — they manage storage themselves (register/login STORE the
// pair; logout clears it after revoking server-side). Error handling: the
// envelope's message is re-thrown with the code attached for the UI.
async function authRequest(path, body) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const envelope = await response.json();
  if (!response.ok || envelope.status !== "success") {
    const err = envelope.status === "error" ? envelope : {};
    throw Object.assign(new Error(err.message || "Authentication failed."), {
      code: err.code || `http_${response.status}`,
    });
  }
  return envelope.data;
}

export async function authRegister(email, password, fullName) {
  const data = await authRequest("/api/auth/register", {
    email,
    password,
    full_name: fullName,
  });
  setTokens(data.access_token, data.refresh_token);
  return data;
}

export async function authLogin(email, password) {
  const data = await authRequest("/api/auth/login", { email, password });
  setTokens(data.access_token, data.refresh_token);
  return data;
}

export async function authLogout(refreshToken) {
  if (!refreshToken) return;
  try {
    // Best-effort: the server-side revoke matters more than this call's
    // success — the local tokens are cleared by the caller either way.
    await authRequest("/api/auth/logout", { refresh_token: refreshToken });
  } catch {
    // network failure on logout — local state is cleared regardless
  }
}

export async function fetchMe(accessToken) {
  // GET /auth/me carries the token in the HEADER (spec 04) — a direct fetch
  // rather than the POST-only authRequest helper.
  const response = await fetch(`${API_BASE_URL}/api/auth/me`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  const envelope = await response.json();
  if (!response.ok || envelope.status !== "success") {
    const err = envelope.status === "error" ? envelope : {};
    throw Object.assign(new Error(err.message || "Session invalid."), {
      code: err.code || `http_${response.status}`,
    });
  }
  return envelope.data;
}
