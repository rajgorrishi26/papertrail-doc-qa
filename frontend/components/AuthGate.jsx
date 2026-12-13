"use client";
// The (app) guard + chrome (M1A): the JWT guard, the user strip, and the
// topbar live HERE so /login (outside the (app) route group) renders with
// no topbar at all — the root layout keeps only <html>/<body>.
//
// Guard flow (spec 07): no token → redirect /login; a token that fails
// /auth/me → cleared + redirect; otherwise render the app chrome around the
// active route. Logout revokes server-side (best-effort) and clears local.

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { authLogout, clearTokens, fetchMe, getAccessToken } from "../lib/auth";

const NAV_ITEMS = [
  { label: "Documents", href: "/" },
  { label: "Stats", href: "/stats" },
  { label: "Eval", href: "/eval" },
];

export default function AuthGate({ children }) {
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(true);
  const router = useRouter();

  useEffect(() => {
    const token = getAccessToken();
    if (!token) {
      router.replace("/login");
      return;
    }
    fetchMe(token)
      .then(setUser)
      .catch(() => {
        // Invalid/expired session — api.js already ran the silent refresh;
        // reaching here means the session is truly over.
        clearTokens();
        router.replace("/login");
      })
      .finally(() => setChecking(false));
  }, [router]);

  async function handleLogout() {
    // Server-side revoke is best-effort; the local session dies either way.
    try {
      await authLogout(localStorage.getItem("papertrail_refresh"));
    } catch {
      // network failure — local state is cleared regardless
    }
    clearTokens();
    router.replace("/login");
  }

  if (checking) {
    return <div className="p-6 text-sm text-[#9aa7b5]">Checking session…</div>;
  }
  if (!user) {
    return null;   // redirecting to /login — render nothing meanwhile
  }

  return (
    <>
      <header className="flex h-[52px] items-center gap-6 border-b border-[#2a3340] bg-[#161b22] px-5">
        <span className="text-base font-bold text-[#f5b84c]">PaperTrail</span>
        <nav className="flex items-center gap-5 text-[15px]">
          <a href="/" className="flex items-center gap-1.5 font-semibold text-[#e8eef5] transition-colors hover:text-white">
            Documents
          </a>
          {/* The Q&A workspace is reached per-document (library rows) — the
              nav entry stays a muted placeholder per the design decisions. */}
          <span className="flex cursor-not-allowed items-center gap-1.5 text-[#9aa7b5] opacity-45" title="Open Q&A from a document row">
            Q&amp;A
          </span>
          <a href="/stats" className="flex items-center gap-1.5 text-[#9aa7b5] transition-colors hover:text-white">
            Stats
          </a>
          <a href="/eval" className="flex items-center gap-1.5 text-[#9aa7b5] transition-colors hover:text-white">
            Eval
          </a>
        </nav>
        <span className="ml-auto flex items-center gap-3 text-[13px] text-[#9aa7b5]">
          <span className="font-medium text-[#e8eef5]">{user.email}</span>
          <span className="rounded-full border border-[#5a4a1a] bg-[#2a2413] px-2 py-0.5 text-xs text-[#d4a72c]">
            {user.role}
          </span>
          <button type="button" className="btn sm" onClick={handleLogout}>
            Logout
          </button>
        </span>
      </header>
      <main>{children}</main>
    </>
  );
}
