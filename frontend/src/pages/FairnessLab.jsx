import React, { useEffect, useState } from "react";
import { api } from "../api.js";

export default function FairnessLab() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/fairness").then(setData).catch((e) => setError(e.message));
  }, []);

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Fairness Lab</h1>
          <p className="muted">Counterfactual invariance check (optional stretch feature). Small synthetic tests are indicative only.</p>
        </div>
      </header>
      {error && <div className="alert error">{error}</div>}
      {!data && !error && <div className="panel empty">Loading fairness results…</div>}
      {data && data.status !== "available" && (
        <div className="panel empty">
          No counterfactual test has been run yet. Use the synthetic evaluation script and record actual results here.
        </div>
      )}
      {data && data.status === "available" && (
        <>
          <div className="stat-grid">
            <div className="stat-card"><div className="stat-value">{data.invariance_rate ?? "—"}</div><div className="stat-label">Invariance under tested changes</div></div>
            <div className="stat-card"><div className="stat-value">{data.pairs ?? "—"}</div><div className="stat-label">Test pairs</div></div>
            <div className="stat-card"><div className="stat-value">{data.differences ?? "—"}</div><div className="stat-label">Differences observed</div></div>
          </div>
          <section className="panel">
            <h2>Limitations</h2>
            <p className="muted">{data.limitations}</p>
            <p className="muted small">Attributes changed: {(data.attributes_changed || []).join(", ")} · generated {data.generated_at}</p>
          </section>
        </>
      )}
    </div>
  );
}
