import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";
import { formatIST } from "../utils/formatDate.js";

function Metric({ label, value, hint }) {
  return (
    <div className="stat-card">
      <div className="stat-value">{value ?? "—"}</div>
      <div className="stat-label">{label}</div>
      {hint && <div className="muted small">{hint}</div>}
    </div>
  );
}

function statusLabel(status) {
  if (status === "available") return "Available";
  if (status === "not_run") return "Not run yet";
  return status || "Not available";
}

export default function Compliance() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/compliance/dashboard").then(setData).catch((e) => setError(e.message));
  }, []);

  if (error) return <div className="panel empty">{error}</div>;
  if (!data) return <div className="panel empty">Loading fairness and quality overview…</div>;

  const f = data.fairness || {};
  const ev = data.evaluation || {};

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Fairness &amp; review quality</h1>
          <p>
            A plain-language view of how consistently the system handles resumes, how well it finds
            supporting evidence, and which screening runs need a human check.
          </p>
        </div>
        <span className="pill">Updated {formatIST(data.generated_at)}</span>
      </header>

      <div className="stat-grid">
        <Metric label="Screenings" value={data.counts.screenings} />
        <Metric label="Human decisions" value={data.counts.decisions}
                hint={`${data.counts.overrides} overrides`} />
        <Metric label="Awaiting review" value={data.counts.awaiting_review} />
        <Metric label="Resumes needing safety review" value={data.privacy.injection_flagged_resumes} />
      </div>

      <div className="two-col">
        <section className="panel">
          <div className="panel-head">
            <h2>Consistency check</h2>
            <span className={`badge ${f.status === "available" ? "green" : "amber"}`}>{statusLabel(f.status)}</span>
          </div>
          <p className="muted small">
            The same qualifications with different personal details should receive the same result.
          </p>
          <dl className="facts">
            <div><dt>Same result rate</dt><dd>{f.invariance_rate || "—"}</dd></div>
            <div><dt>Resume pairs checked</dt><dd>{f.pairs ?? "—"}</dd></div>
            <div><dt>Pairs with differences</dt><dd>{f.differences ?? "—"}</dd></div>
            <div><dt>Evidence text unchanged</dt><dd>{String(f.chunks_identical)}</dd></div>
          </dl>
          {f.limitations && <p className="muted small">{f.limitations}</p>}
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2>How well evidence is found</h2>
            <span className={`badge ${ev.status === "available" ? "green" : "amber"}`}>{statusLabel(ev.status)}</span>
          </div>
          <dl className="facts">
            <div><dt>Relevant evidence found</dt><dd>{ev.recall_at_3 || "—"}</dd></div>
            <div><dt>Evidence shown is relevant</dt><dd>{ev.precision_at_3 || "—"}</dd></div>
            <div><dt>Quotes match resume</dt><dd>{ev.citation_accuracy || "—"}</dd></div>
            <div><dt>Missing evidence correctly identified</dt><dd>{ev.missing_evidence_accuracy || "—"}</dd></div>
            <div><dt>Examples checked</dt><dd>{ev.dataset_size || "—"}</dd></div>
          </dl>
          <p className="muted small mb-0">
            These checks use a fixed set of sample resumes and are not a guarantee about every candidate.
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
          <h2>What the team should know</h2>
          <span className="pill">Responsible AI v1</span>
        </div>
        <ul className="flag-list">
          {data.governance_notes.map((note, i) => <li key={i}>{note}</li>)}
        </ul>
        <p className="muted small mb-0">
          Job criteria are checked to keep personal traits unrelated to the role out of the decision.
        </p>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Screenings that need attention</h2>
          <span className="pill">{data.incidents.length}</span>
        </div>
        {!data.incidents.length && <div className="empty">No screenings currently need a manual check.</div>}
        {!!data.incidents.length && (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Candidate</th><th>Job</th><th>Status</th><th>What needs checking</th><th>When (IST)</th></tr></thead>
              <tbody>
                {data.incidents.map((i) => (
                  <tr key={i.screening_id}>
                    <td><Link to={`/screening/${i.screening_id}`}>{i.candidate}</Link></td>
                    <td>{i.job || "—"}</td>
                    <td><StatusBadge value={i.status} /></td>
                    <td className="small">
                      {!!i.errors.length && (
                        <div className="badge red">
                          A screening step did not complete; please review the resume evidence.
                        </div>
                      )}
                      {(i.validation_flags || []).slice(0, 4).map((fl, n) => (
                        <div key={`f${n}`} className="muted small">{fl.message || "Please check the cited resume evidence."}</div>
                      ))}
                      {i.flag_count > 4 && <div className="muted small">+{i.flag_count - 4} more</div>}
                    </td>
                    <td className="muted small">{formatIST(i.created_at)}</td>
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
              <thead><tr><th>Screening</th><th>Decision</th><th>AI advice</th><th>Recorded by</th><th>Reason</th><th>When (IST)</th></tr></thead>
              <tbody>
                {data.recent_decisions.map((d) => (
                  <tr key={d.screening_id}>
                    <td><Link to={`/screening/${d.screening_id}`}>Run #{d.screening_id}</Link></td>
                    <td><StatusBadge value={d.final_decision} /></td>
                    <td>{d.action === "override" ? "Changed" : "Agreed"}</td>
                    <td>{d.recorded_by || "—"}</td>
                    <td className="small">{d.rationale}</td>
                    <td className="muted small">{formatIST(d.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

    </div>
  );
}
