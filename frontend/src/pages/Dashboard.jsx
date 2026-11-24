import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";

const cards = [
  ["active_jobs", "Active jobs"],
  ["approved_jobs", "Approved jobs"],
  ["resumes_uploaded", "Resumes uploaded"],
  ["awaiting_review", "Awaiting review"],
  ["manual_review", "Manual-review cases"],
  ["completed", "Completed decisions"],
];

export default function Dashboard({ user }) {
  const [stats, setStats] = useState(null);
  const [screenings, setScreenings] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api("/dashboard"), api("/screenings")])
      .then(([s, rows]) => {
        setStats(s);
        setScreenings(rows.slice(0, 6));
      })
      .catch((e) => setError(e.message));
  }, []);

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p className="muted">
            Live values from the database. Signed in as {user?.name} ({user?.role.replace("_", " ")}).
          </p>
        </div>
        <Link className="btn" to="/candidates">New screening</Link>
      </header>
      {error && <div className="alert error">{error}</div>}
      <div className="stat-grid">
        {cards.map(([key, label]) => (
          <div className="stat-card" key={key}>
            <div className="stat-value">{stats ? stats[key] : "—"}</div>
            <div className="stat-label">{label}</div>
          </div>
        ))}
      </div>

      <section className="panel">
        <div className="panel-head">
          <h2>Recent screening runs</h2>
          <Link to="/screening" className="link">View all</Link>
        </div>
        {!screenings.length && <div className="empty">No screening runs yet. Create an approved job, upload a resume and start a run.</div>}
        {!!screenings.length && (
          <table>
            <thead>
              <tr><th>Candidate</th><th>Job</th><th>Status</th><th>Coverage</th><th>Decision</th></tr>
            </thead>
            <tbody>
              {screenings.map((s) => (
                <tr key={s.id}>
                  <td><Link to={`/screening/${s.id}`}>{s.candidate_reference}</Link></td>
                  <td>{s.job_title}</td>
                  <td>{s.status.replaceAll("_", " ")}</td>
                  <td>{s.evidence_coverage == null ? "—" : `${s.evidence_coverage}%`}</td>
                  <td>{s.decision || "Pending human review"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="panel callout">
        <h2>Responsible workflow</h2>
        <div className="flow">
          <span>Resume intake</span><i>→</i><span>Chunk + embed</span><i>→</i><span>Top-3 retrieval</span>
          <i>→</i><span>Grounded assessment</span><i>→</i><span>Responsible-AI validation</span>
          <i>→</i><span className="flow-accent">Human review pause</span><i>→</i><span>Report</span>
        </div>
        <p className="muted small">
          The AI never shortlists, rejects or hires. Only a reviewer can record a final decision,
          and a report cannot exist without that decision and a rationale.
        </p>
      </section>
    </div>
  );
}
