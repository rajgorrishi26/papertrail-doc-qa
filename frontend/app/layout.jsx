// Root layout — topbar per design language v3: amber wordmark, 14px nav,
// visible border. Only the Library + Q&A are live; other screens land with
// their milestones and stay muted until then.
import "./globals.css";

const NAV_ITEMS = [
  { label: "Documents", href: "/", enabled: true },
  { label: "Q&A", href: "/qa", enabled: false, milestone: "later M5 phases" },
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
        <header className="flex h-[52px] items-center gap-5 border-b border-[#2a3340] bg-[#161b22] px-5">
          <span className="text-base font-bold text-[#f5b84c]">PaperTrail</span>
          <nav className="flex items-center gap-4 text-sm">
            {NAV_ITEMS.map((item) =>
              item.enabled ? (
                <a key={item.label} href={item.href} className="font-semibold text-[#e8eef5] hover:text-white">
                  {item.label}
                </a>
              ) : (
                <span
                  key={item.label}
                  className="cursor-not-allowed text-[#9aa7b5] opacity-45"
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
