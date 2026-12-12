// Root layout — every page inherits this header and dark theme.
import "./globals.css";

// Nav placeholders: only the Library is live; the other screens land with
// their milestones (M5 Q&A, M6 stats/eval) — disabled until then (spec 07).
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
      <body className="min-h-screen bg-gray-950 text-gray-100">
        <header className="flex items-center justify-between border-b border-gray-800 px-6 py-4">
          <span className="text-lg font-bold">📜 PaperTrail</span>
          <nav className="flex items-center gap-4 text-sm">
            {NAV_ITEMS.map((item) =>
              item.enabled ? (
                <a key={item.label} href={item.href} className="text-gray-200 hover:text-white">
                  {item.label}
                </a>
              ) : (
                <span
                  key={item.label}
                  className="cursor-not-allowed text-gray-600"
                  title={`Arrives in ${item.milestone}`}
                >
                  {item.label}
                </span>
              ),
            )}
          </nav>
        </header>
        <main className="p-6">{children}</main>
      </body>
    </html>
  );
}
