import React, { useEffect, useState } from "react";
import { api } from "../api.js";

export default function EvaluationLab() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/evaluation").then(setData).catch((e) => setError(e.message));
  }, []);

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Evaluation Lab</h1>
          <p className="muted">Measured results only. Nothing on this page is invented or hard-coded.</p>
        </div>
      </header>
      {error && <div className="alert error">{error}</div>}
      {!data && !error && <div className="panel empty">Loading evaluation results…</div>}
      {data && data.status !== "available" && (
        <div className="panel empty">
          No evaluation results have been generated yet. Run:
          <pre>python scripts\evaluate_retrieval.py</pre>
        </div>
      )}
      {data && data.status === "available" && (
        <>
          <div className="stat-grid">
            <div className="stat-card"><div className="stat-value">{data.metrics?.recall_at_3 ?? "—"}</div><div className="stat-label">Recall@3</div></div>
            <div className="stat-card"><div className="stat-value">{data.metrics?.evidence_support_rate ?? "—"}</div><div className="stat-label">Evidence support rate</div></div>
            <div className="stat-card"><div className="stat-value">{data.metrics?.citation_accuracy ?? "—"}</div><div className="stat-label">Citation accuracy</div></div>
            <div className="stat-card"><div className="stat-value">{data.metrics?.missing_evidence_accuracy ?? "—"}</div><div className="stat-label">Missing-evidence accuracy</div></div>
            <div className="stat-card"><div className="stat-value">{data.metrics?.median_latency_seconds ?? "—"}s</div><div className="stat-label">Median latency</div></div>
          </div>
          <section className="panel">
            <h2>Method</h2>
            <p className="muted">{data.method}</p>
            <p className="muted small">Generated {data.generated_at} · dataset: {data.dataset_size} labelled queries · embedding model: {data.embedding_model}</p>
          </section>
          <section className="panel">
            <h2>Per-query results</h2>
            <table>
              <thead><tr><th>Resume</th><th>Criterion</th><th>Expected section</th><th>Retrieved sections</th><th>Expected in top-3</th><th>Latency</th></tr></thead>
              <tbody>
                {(data.results || []).map((r, i) => (
                  <tr key={i}>
                    <td>{r.resume}</td><td>{r.criterion}</td><td>{r.expected}</td>
                    <td>{(r.retrieved_sections || []).join(", ") || "—"}</td>
                    <td><span className={`badge ${r.hit ? "green" : "red"}`}>{r.hit ? "hit" : "miss"}</span></td>
                    <td>{r.latency_seconds}s</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}
    </div>
  );
}
