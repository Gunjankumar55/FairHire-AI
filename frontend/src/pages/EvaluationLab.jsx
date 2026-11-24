import React, { useEffect, useState } from "react";
import { api } from "../api.js";

const METRIC_HELP = {
  recall_at_3: ["Recall@3", "Share of labelled criteria whose expected resume section appeared in the top-3 retrieved chunks."],
  evidence_support_rate: ["Evidence support rate", "Share of supporting quotes that actually appear in the cited chunk."],
  citation_accuracy: ["Citation accuracy", "Share of cited chunk ids that are real chunks retrieved for that criterion."],
  missing_evidence_accuracy: ["Missing-evidence accuracy", "Share of no-evidence criteria correctly marked Not Evidenced instead of invented."],
  median_latency_seconds: ["Median retrieval latency", "Median time to retrieve top-3 chunks per criterion on the demo machine."],
};

export default function EvaluationLab() {
  const [data, setData] = useState(null);
  const [fairness, setFairness] = useState(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState("retrieval");

  useEffect(() => {
    Promise.all([api("/evaluation"), api("/fairness")])
      .then(([evaluation, fair]) => { setData(evaluation); setFairness(fair); })
      .catch((e) => setError(e.message));
  }, []);

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Evaluation</h1>
          <p>
            Measured results, not marketing claims. This page answers “how do we know the retrieval and
            grounding actually work?” using a small labelled synthetic set.
          </p>
        </div>
      </header>

      {error && <div className="alert error">{error}</div>}

      <section className="panel callout">
        <h2>What is this page?</h2>
        <p className="mb-0">
          The Evaluation Lab runs the RAG layer against known answers. For each labelled criterion we know
          which resume section should be retrieved, which chunk supports it, and whether the criterion has
          no evidence at all. The script records the outcome in <span className="kbd">docs/evaluation_results.json</span>;
          this page reads that file. Nothing here is typed in by hand.
        </p>
      </section>

      <div className="tabs">
        <button className={`tab ${tab === "retrieval" ? "active" : ""}`} onClick={() => setTab("retrieval")}>Retrieval &amp; grounding</button>
        <button className={`tab ${tab === "fairness" ? "active" : ""}`} onClick={() => setTab("fairness")}>Fairness check</button>
      </div>

      {tab === "retrieval" && (
        <>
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
                <div className="stat-card"><div className="stat-value">{data.metrics?.evidence_support_rate ?? "—"}</div><div className="stat-label">Evidence support</div></div>
                <div className="stat-card"><div className="stat-value">{data.metrics?.citation_accuracy ?? "—"}</div><div className="stat-label">Citation accuracy</div></div>
                <div className="stat-card"><div className="stat-value">{data.metrics?.missing_evidence_accuracy ?? "—"}</div><div className="stat-label">Missing evidence</div></div>
                <div className="stat-card"><div className="stat-value">{data.metrics?.median_latency_seconds ?? "—"}s</div><div className="stat-label">Median latency</div></div>
              </div>

              <section className="panel">
                <h2>What each number means</h2>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Metric</th><th>Definition</th></tr></thead>
                    <tbody>
                      {Object.entries(METRIC_HELP).map(([key, [label, help]]) => (
                        <tr key={key}>
                          <td><strong>{label}</strong></td>
                          <td>{help}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="muted small" style={{ marginTop: 12 }}>
                  Method: {data.method} · generated {data.generated_at} · dataset {data.dataset_size} labelled
                  queries · embedding model {data.embedding_model}
                </p>
              </section>

              <section className="panel">
                <h2>Per-query results</h2>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Resume</th><th>Criterion</th><th>Expected section</th><th>Retrieved sections</th><th>Hit</th><th>Latency</th></tr></thead>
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
                </div>
                <p className="muted small" style={{ marginTop: 12 }}>
                  Limitations: this is a small synthetic set designed to test the pipeline, not a
                  statistically representative benchmark. It proves the method and exposes failure cases.
                </p>
              </section>
            </>
          )}
        </>
      )}

      {tab === "fairness" && (
        <>
          {!fairness && !error && <div className="panel empty">Loading fairness results…</div>}
          {fairness && fairness.status !== "available" && (
            <div className="panel empty">
              No counterfactual test has been run yet. The check changes one protected attribute at a time
              in a synthetic resume and compares the resulting assessment statuses.
            </div>
          )}
          {fairness && fairness.status === "available" && (
            <>
              <div className="stat-grid">
                <div className="stat-card"><div className="stat-value">{fairness.invariance_rate ?? "—"}</div><div className="stat-label">Invariance rate</div></div>
                <div className="stat-card"><div className="stat-value">{fairness.pairs ?? "—"}</div><div className="stat-label">Test pairs</div></div>
                <div className="stat-card"><div className="stat-value">{fairness.differences ?? "—"}</div><div className="stat-label">Differences observed</div></div>
              </div>
              <section className="panel">
                <h2>What was tested</h2>
                <p className="muted">{fairness.limitations}</p>
                <p className="muted small mb-0">
                  Attributes changed: {(fairness.attributes_changed || []).join(", ")} · generated {fairness.generated_at}
                </p>
              </section>
              <div className="callout-note">
                <strong>How to read this:</strong> a high invariance rate means changing a protected
                attribute in the synthetic text did not change the assessment. It is supporting evidence,
                not a guarantee of fairness in production.
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
