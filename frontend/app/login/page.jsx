"use client";
// Screen 0 — Login/Register (spec 07, outside the (app) group: no topbar).
// One card, toggle mode (sign in ↔ register), inline error display, and a
// redirect into the library on success. Auth calls live in lib/auth.js.

import { useState } from "react";
import { useRouter } from "next/navigation";
import { authLogin, authRegister } from "../../lib/auth";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState("login");   // "login" | "register"
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === "register") {
        await authRegister(email, password, fullName);
      } else {
        await authLogin(email, password);
      }
      router.replace("/");   // tokens are stored by lib/auth — the guard lets us in
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#12161c] px-5">
      <div className="w-[420px] rounded-[10px] border border-[#2a3340] bg-[#1a2029] shadow-card">
        {/* Brand header — quiet, no marketing theater (design language v3). */}
        <div className="px-9 py-10">
          <h2 className="mb-1 text-2xl font-semibold">Sign in to PaperTrail</h2>
          <p className="text-sm text-[#9aa7b5]">
            Citation-verified Q&amp;A over your document library.
          </p>
        </div>
        <div className="border-t border-[#2a3340] bg-[#161b22] px-9 py-8">
          <form onSubmit={submit}>
            <label className="mb-1.5 block text-xs text-[#9aa7b5]" htmlFor="email">
              Email
            </label>
            <input
              id="email"
              type="email"
              className="input mb-4 w-full"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              autoComplete="email"
              required
            />
            <label className="mb-1.5 block text-xs text-[#9aa7b5]" htmlFor="password">
              Password
            </label>
            <input
              id="password"
              type="password"
              className="input mb-4 w-full"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete={mode === "register" ? "new-password" : "current-password"}
              minLength={mode === "register" ? 8 : undefined}
              required
            />
            {mode === "register" && (
              <>
                <label className="mb-1.5 block text-xs text-[#9aa7b5]" htmlFor="fullName">
                  Full name <span className="text-[#6e7681]">(optional)</span>
                </label>
                <input
                  id="fullName"
                  type="text"
                  className="input mb-4 w-full"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                />
              </>
            )}

            {error && <p className="mb-3 text-sm text-[#f87171]">{error}</p>}

            <button type="submit" className="btn primary w-full" disabled={busy}>
              {busy ? "Working…" : mode === "register" ? "Create account" : "Sign in"}
            </button>
          </form>
          <p className="mt-4 text-[13px] text-[#9aa7b5]">
            {mode === "login" ? "No account? " : "Already registered? "}
            <button
              type="button"
              className="font-semibold text-[#f5b84c] hover:underline"
              onClick={() => {
                setMode(mode === "login" ? "register" : "login");
                setError(null);
              }}
            >
              {mode === "login" ? "Register" : "Sign in"}
            </button>
            {mode === "register" && (
              <span className="block mt-2">
                The first account created becomes the administrator.
              </span>
            )}
          </p>
        </div>
      </div>
    </div>
  );
}
