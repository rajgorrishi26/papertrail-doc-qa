// Root layout — every page inherits this header and dark theme.
import "./globals.css";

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
          <span className="text-sm text-gray-400">
            Citation-verified document Q&amp;A
          </span>
        </header>
        <main className="p-6">{children}</main>
      </body>
    </html>
  );
}
