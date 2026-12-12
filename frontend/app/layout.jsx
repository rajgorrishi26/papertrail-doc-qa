// Root layout — topbar per design language v2: wordmark + nav, no tagline,
// no emoji logo. Only the Library is live; other screens land with their
// milestones (M5 Q&A, M6 stats/eval) and stay muted/disabled until then.
import "./globals.css";

const NAV_ITEMS = [
  { label: "Documents", href: "/", enabled: true },
  { label: "Q&A", href: "/qa", enabled: false, milestone: "M5" },
  { label: "Stats", href: "/stats", enabled: false, milestone: "M6" },
  { label: "Eval", href: "/eval", enabled: false, milestone: "M6" },
];

export const metadata = {
  title: "PaperTrail",
  description: "Multi-modal document ETL & citation-verified Q&A",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>
        <header className="flex h-10 items-center gap-4 border-b border-[#262b31] bg-[#131619] px-4">
          <span className="text-[13px] font-semibold tracking-wide">PaperTrail</span>
          <nav className="flex items-center gap-3.5 text-xs">
            {NAV_ITEMS.map((item) =>
              item.enabled ? (
                <a key={item.label} href={item.href} className="text-[#d7dde3] hover:text-white">
                  {item.label}
                </a>
              ) : (
                <span
                  key={item.label}
                  className="cursor-not-allowed text-[#8b949e] opacity-50"
                  title={`Arrives in ${item.milestone}`}
                >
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
