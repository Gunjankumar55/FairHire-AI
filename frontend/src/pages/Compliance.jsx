import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";

function Metric({ label, value, hint }) {
  return (
    <div className="stat-card">
      <div className="stat-value">{value ?? "—"}</div>
      <div className="stat-label">{label}</div>
      {hint && <div className="muted small">{hint}</div>}
    </div>
  );
}

export default function Compliance() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/compliance/dashboard").then(setData).catch((e) => setError(e.message));
  }, []);

  if (error) return <div className="panel empty">{error}</div>;
  if (!data) return <div className="panel empty">Loading compliance overview…</div>;

  const f = data.fairness || {};
  const ev = data.evaluation || {};

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Compliance &amp; responsible AI</h1>
          <p>
            HR Compliance reviews fairness checks, evidence quality, validation incidents and governance
            notes. This role can flag concerns and inspect the audit trail, but does not make the recruiter's
            final candidate decision.
          </p>
        </div>
        <span className="pill">Generated {new Date(data.generated_at).toLocaleString()}</span>
      </header>

      <div className="stat-grid">
        <Metric label="Screenings" value={data.counts.screenings} />
        <Metric label="Human decisions" value={data.counts.decisions}
                hint={`${data.counts.overrides} overrides`} />
        <Metric label="Awaiting review" value={data.counts.awaiting_review} />
        <Metric label="Injection-flagged resumes" value={data.privacy.injection_flagged_resumes} />
      </div>

      <div className="two-col">
        <section className="panel">
          <div className="panel-head">
            <h2>Fairness check</h2>
            <span className={`badge ${f.status === "available" ? "green" : "amber"}`}>{f.status}</span>
          </div>
          <p className="muted small">
            Two resumes with identical qualifications, differing only in identity header fields.
          </p>
          <dl className="facts">
            <div><dt>Invariance</dt><dd>{f.invariance_rate || "—"}</dd></div>
            <div><dt>Pairs tested</dt><dd>{f.pairs ?? "—"}</dd></div>
            <div><dt>Differences</dt><dd>{f.differences ?? "—"}</dd></div>
            <div><dt>Chunks identical</dt><dd>{String(f.chunks_identical)}</dd></div>
          </dl>
          {f.limitations && <p className="muted small">{f.limitations}</p>}
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2>Evidence quality</h2>
            <span className={`badge ${ev.status === "available" ? "green" : "amber"}`}>{ev.status}</span>
          </div>
          <dl className="facts">
            <div><dt>Recall@3</dt><dd>{ev.recall_at_3 || "—"}</dd></div>
            <div><dt>Precision@3</dt><dd>{ev.precision_at_3 || "—"}</dd></div>
            <div><dt>Citation accuracy</dt><dd>{ev.citation_accuracy || "—"}</dd></div>
            <div><dt>Missing evidence</dt><dd>{ev.missing_evidence_accuracy || "—"}</dd></div>
            <div><dt>Labelled queries</dt><dd>{ev.dataset_size || "—"}</dd></div>
          </dl>
          <p className="muted small mb-0">
            Provider used in the evaluation is recorded in the JSON (deterministic offline client).
          </p>
        </section>
      </div>

      <section className="panel">
        <h2>Decision mix</h2>
        <div className="row" style={{ flexWrap: "wrap" }}>
          {Object.entries(data.decision_mix).map(([key, value]) => (
            <div className="stat-card" key={key} style={{ minWidth: 140 }}>
              <div className="stat-value">{value}</div>
              <div className="stat-label"><StatusBadge value={key} /></div>
            </div>
          ))}
        </div>
        <p className="muted small">
          Decisions are recorded by the recruiter with a mandatory rationale. The AI advisory is kept
          separately and never overwritten.
        </p>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Governance notes</h2>
          <span className="pill">Responsible AI v1</span>
        </div>
        <ul className="flag-list">
          {data.governance_notes.map((note, i) => <li key={i}>{note}</li>)}
        </ul>
        <p className="muted small mb-0">
          Prohibited criteria categories screened at job creation:{" "}
          {data.prohibited_criteria_categories.join(", ")}.
        </p>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Incidents &amp; attention items</h2>
          <span className="pill">{data.incidents.length}</span>
        </div>
        {!data.incidents.length && <div className="empty">No validation flags or workflow errors recorded.</div>}
        {!!data.incidents.length && (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Candidate</th><th>Job</th><th>Status</th><th>Errors / flags</th><th>When</th></tr></thead>
              <tbody>
                {data.incidents.map((i) => (
                  <tr key={i.screening_id}>
                    <td><Link to={`/screening/${i.screening_id}`}>{i.candidate}</Link></td>
                    <td>{i.job || "—"}</td>
                    <td><StatusBadge value={i.status} /></td>
                    <td className="small">
                      {i.errors.map((e, n) => <div key={`e${n}`} className="badge red">{e.code}</div>)}
                      {i.validation_flags.slice(0, 4).map((fl, n) => (
                        <div key={`f${n}`} className="muted small">{fl.severity}: {fl.type}</div>
                      ))}
                      {i.flag_count > 4 && <div className="muted small">+{i.flag_count - 4} more</div>}
                    </td>
                    <td className="muted small">{i.created_at ? new Date(i.created_at).toLocaleString() : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <h2>Recent decisions</h2>
        {!data.recent_decisions.length && <div className="empty">No decisions recorded yet.</div>}
        {!!data.recent_decisions.length && (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Screening</th><th>Decision</th><th>Basis</th><th>Recorded by</th><th>Rationale</th></tr></thead>
              <tbody>
                {data.recent_decisions.map((d) => (
                  <tr key={d.screening_id}>
                    <td><Link to={`/screening/${d.screening_id}`}>Run #{d.screening_id}</Link></td>
                    <td><StatusBadge value={d.final_decision} /></td>
                    <td>{d.action}</td>
                    <td>{d.recorded_by || "—"}</td>
                    <td className="small">{d.rationale}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {!!data.error_events.length && (
        <section className="panel">
          <h2>Error events</h2>
          <div className="table-wrap">
            <table>
              <thead><tr><th>When</th><th>Action</th><th>Role</th><th>Detail</th></tr></thead>
              <tbody>
                {data.error_events.map((e) => (
                  <tr key={e.id}>
                    <td className="muted small">{e.created_at ? new Date(e.created_at).toLocaleString() : "—"}</td>
                    <td><code>{e.action}</code></td>
                    <td>{e.actor_role}</td>
                    <td className="detail-json">{JSON.stringify(e.detail)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
