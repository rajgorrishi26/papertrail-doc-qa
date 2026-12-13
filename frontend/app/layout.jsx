// Root layout — topbar per design language v3 + polish pass: amber wordmark,
// first-class 15px nav with per-item icons and a strong active state.
import "./globals.css";

// Inline stroke icons (v3: no emoji) — one per nav item so the disabled
// entries read as first-class destinations, not afterthoughts.
function NavIcon({ name }) {
  const paths = {
    documents: (
      <>
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
        <path d="M14 2v6h6" />
      </>
    ),
    qa: (
      <>
        <path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z" />
      </>
    ),
    stats: (
      <>
        <path d="M3 3v16a2 2 0 0 0 2 2h16" />
        <path d="M7 16v-5" />
        <path d="M12 16V8" />
        <path d="M17 16v-8" />
      </>
    ),
    eval: (
      <>
        <path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2" />
        <path d="M9 2h6a1 1 0 0 1 1 1v2a1 1 0 0 1-1 1H9a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1z" />
        <path d="m9 14 2 2 4-4" />
      </>
    ),
  };
  return (
    <svg viewBox="0 0 24 24" className="icon" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}

const NAV_ITEMS = [
  { label: "Documents", href: "/", icon: "documents", enabled: true },
  { label: "Q&A", href: "/qa", icon: "qa", enabled: false, milestone: "the full Q&A phase" },
  // M6: the Stats + Eval screens are LIVE — first-class links now.
  { label: "Stats", href: "/stats", icon: "stats", enabled: true },
  { label: "Eval", href: "/eval", icon: "eval", enabled: true },
];

export const metadata = {
  title: "PaperTrail",
  description: "Multi-modal document ETL & citation-verified Q&A",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>
        <header className="flex h-[52px] items-center gap-6 border-b border-[#2a3340] bg-[#161b22] px-5">
          <span className="text-base font-bold text-[#f5b84c]">PaperTrail</span>
          <nav className="flex items-center gap-5 text-[15px]">
            {NAV_ITEMS.map((item) =>
              item.enabled ? (
                <a
                  key={item.label}
                  href={item.href}
                  className="flex items-center gap-1.5 font-semibold text-[#e8eef5] transition-colors hover:text-white"
                >
                  <NavIcon name={item.icon} />
                  {item.label}
                </a>
              ) : (
                <span
                  key={item.label}
                  className="flex cursor-not-allowed items-center gap-1.5 text-[#9aa7b5] opacity-45"
                  title={`Arrives in ${item.milestone}`}
                >
                  <NavIcon name={item.icon} />
                  {item.label}
                </span>
              ),
            )}
          </nav>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
