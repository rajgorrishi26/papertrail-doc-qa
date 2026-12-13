"use client";
// The (app) route group's layout (M1A): everything behind the JWT guard.
// The chrome (topbar + user strip) lives HERE — /login, outside this group,
// renders bare (root layout keeps only <html>/<body>).
import AuthGate from "../../components/AuthGate";

export default function AppLayout({ children }) {
  return <AuthGate>{children}</AuthGate>;
}
