"use client";
// Screen 4 — Eval (spec 07, v3): the evaluation runs table from
// GET /api/eval/runs — question, expected vs actual, route, latency, and a
// match-score badge (≥0.8 green / ≥0.5 amber / else red). Honest empty
// state: rows appear once the evaluation harness has run.

import { useCallback, useEffect, useState } from "react";
import { api } from "../../../lib/api";

function ScoreBadge({ score }) {
  if (score == null) return <span className="badge b-queued">—</span>;
  const badgeClass = score >= 0.8 ? "b-ready" : score >= 0.5 ? "b-partial" : "b-failed";
  return (
    <span className={`badge ${badgeClass} num`}>
      {Math.round(score * 100)}%
    </span>
  );
}

export default function EvalPage() {
  const [runs, setRuns] = useState([]);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const data = await api.get("/api/eval/runs");
      setRuns(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="mx-auto max-w-5xl px-5 py-5">
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-[20px] font-semibold">Evaluation</h1>
        <button type="button" className="btn sm" onClick={load}>
          Refresh
        </button>
      </div>

      {error && <p className="mb-3 text-sm text-[#f87171]">{error}</p>}

      {runs.length === 0 && !error ? (
        <p className="rounded-[10px] border border-[#2a3340] bg-[#1a2029] p-4 text-sm text-[#9aa7b5]">
          No eval runs yet — they appear here after the evaluation suite runs.
        </p>
      ) : (
        <div className="rounded-[10px] border border-[#2a3340]">
          {/* Header row (grid, not a table — keeps truncation control per
              cell and matches the library rows' invariant machinery). */}
          <div
            className="hidden items-center gap-3 border-b border-[#2a3340] bg-[#161b22] px-4 py-2 text-xs font-semibold uppercase tracking-wide text-[#9aa7b5] md:grid"
            style={{ gridTemplateColumns: "2fr 1.2fr 1.2fr 90px 90px 110px" }}
          >
            <span>Question</span>
            <span>Expected</span>
            <span>Actual</span>
            <span>Route</span>
            <span>Latency</span>
            <span>Match</span>
          </div>
          {runs.map((run) => (
            <div
              key={run.eval_run_id}
              className="grid items-center gap-3 border-b border-[#2a3340] px-4 py-3 text-[13.5px] last:border-b-0 md:grid-cols-[2fr_1.2fr_1.2fr_90px_90px_110px]"
            >
              <span className="min-w-0 truncate" title={run.question}>
                {run.question}
              </span>
              <span className="min-w-0 truncate text-[#9aa7b5]" title={run.expected_answer ?? ""}>
                {run.expected_answer ?? "—"}
              </span>
              <span className="min-w-0 truncate" title={run.actual_answer ?? "no answer"}>
                {run.actual_answer ?? "—"}
              </span>
              <span className="num text-[#9aa7b5]">{run.route ?? "—"}</span>
              <span className="num text-[#9aa7b5]">
                {run.latency_ms != null ? `${run.latency_ms}ms` : "—"}
              </span>
              <span>
                <ScoreBadge score={run.match_score} />
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
