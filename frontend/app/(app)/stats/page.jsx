"use client";
// Screen 3 — Stats (spec 07, v3): headline cards from GET /api/stats, the
// per-route breakdown, the last-7-day activity, and a recent-queries table
// (GET /api/queries, last 20). Pure rendering — data lands via hooks-less
// one-shot fetches (the ledger changes per query; a refresh button beats a
// polling loop here — spec 07 has no live-stats requirement).

import { useCallback, useEffect, useState } from "react";
import { api } from "../../../lib/api";

function StatCard({ value, label }) {
  return (
    <div className="shadow-card rounded-[10px] border border-[#3a4450] bg-[#222a33] px-4 py-4">
      <p className="num text-[26px] font-bold leading-tight">{value}</p>
      <p className="text-[13px] text-[#9aa7b5]">{label}</p>
    </div>
  );
}

export default function StatsPage() {
  const [stats, setStats] = useState(null);
  const [recent, setRecent] = useState([]);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [statsData, recentData] = await Promise.all([
        api.get("/api/stats"),
        api.get("/api/queries?limit=20"),
      ]);
      setStats(statsData || {});
      setRecent(Array.isArray(recentData) ? recentData : []);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const routeEntries = Object.entries(stats?.route_counts ?? {});
  const dailyEntries = stats?.daily_counts ?? [];

  return (
    <div className="mx-auto max-w-5xl px-5 py-5">
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-[20px] font-semibold">Stats</h1>
        <button type="button" className="btn sm" onClick={load}>
          Refresh
        </button>
      </div>

      {error && <p className="mb-3 text-sm text-[#f87171]">{error}</p>}

      {/* Headline cards (spec 07 screen 3): tokens/latency/refusals ledger. */}
      <div className="mb-5 grid grid-cols-2 gap-3.5 md:grid-cols-4">
        <StatCard value={stats ? stats.total_queries : "—"} label="total queries" />
        <StatCard
          value={stats ? `${Math.round((stats.refusal_rate ?? 0) * 100)}%` : "—"}
          label={`refused (${stats ? stats.refused_count : "—"})`}
        />
        <StatCard
          value={stats ? `${((stats.avg_latency_ms ?? 0) / 1000).toFixed(1)}s` : "—"}
          label="avg latency"
        />
        <StatCard
          value={stats ? `${(stats.tokens_in_sum ?? 0) + (stats.tokens_out_sum ?? 0)}` : "—"}
          label={`tokens (in ${stats ? stats.tokens_in_sum : "—"} / out ${stats ? stats.tokens_out_sum : "—"})`}
        />
      </div>

      {/* Per-route breakdown + last-7-day activity, side by side on wide. */}
      <div className="mb-5 grid gap-3.5 md:grid-cols-2">
        <div className="rounded-[10px] border border-[#2a3340] bg-[#1a2029] p-4">
          <p className="section-label mb-2">By route</p>
          {routeEntries.length === 0 && <p className="text-sm text-[#9aa7b5]">No queries yet.</p>}
          {routeEntries.map(([route, count]) => (
            <p key={route} className="num flex justify-between text-sm">
              <span className="text-[#e8eef5]">{route}</span>
              <span className="text-[#9aa7b5]">{count}</span>
            </p>
          ))}
        </div>
        <div className="rounded-[10px] border border-[#2a3340] bg-[#1a2029] p-4">
          <p className="section-label mb-2">Last 7 days</p>
          {dailyEntries.length === 0 && <p className="text-sm text-[#9aa7b5]">No queries in the last 7 days.</p>}
          {dailyEntries.map((entry) => (
            <p key={entry.day} className="num flex justify-between text-sm">
              <span className="text-[#e8eef5]">{entry.day}</span>
              <span className="text-[#9aa7b5]">{entry.count}</span>
            </p>
          ))}
        </div>
      </div>

      {/* Recent queries — the ledger's face (spec 07 screen 3 table). */}
      <p className="section-label mb-2">Recent queries</p>
      <div className="rounded-[10px] border border-[#2a3340]">
        {recent.length === 0 ? (
          <p className="p-4 text-sm text-[#9aa7b5]">
            No queries yet — ask something in the Q&amp;A workspace.
          </p>
        ) : (
          recent.map((query) => (
            <div
              key={query.query_log_id}
              className="num flex items-center gap-3 border-b border-[#2a3340] px-4 py-2.5 text-[13.5px] last:border-b-0"
            >
              <span className={`badge ${query.refused ? "b-failed" : "b-ready"}`}>
                {query.refused ? "refused" : query.route || "?"}
              </span>
              <span className="min-w-0 flex-1 truncate" title={query.question}>
                {query.question}
              </span>
              <span className="shrink-0 text-[#9aa7b5]">
                {query.latency_ms ?? 0}ms · {query.tokens_in ?? 0}/{query.tokens_out ?? 0} tok
              </span>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
