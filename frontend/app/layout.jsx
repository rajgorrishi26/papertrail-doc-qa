// Root layout — deliberately BARE (M1A): the app chrome moved into the
// (app) route group's layout (behind the JWT guard), so /login renders
// with no topbar. Auth flows are client-side from here on.
import "./globals.css";

export const metadata = {
  title: "PaperTrail",
  description: "Multi-modal document ETL & citation-verified Q&A",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
