import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";

export default function ScreeningList() {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => { api("/screenings").then(setRows).catch((e) => setError(e.message)); }, []);

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Screening Runs</h1>
          <p className="muted">Every run preserves its criteria version, evidence, validation result and human decision.</p>
        </div>
      </header>
      {error && <div className="alert error">{error}</div>}
      <section className="panel">
        {!rows.length && <div className="empty">No screening runs yet.</div>}
        {!!rows.length && (
          <table>
            <thead>
              <tr><th>#</th><th>Candidate</th><th>Job</th><th>Status</th><th>Coverage</th><th>Flags</th><th>Human decision</th><th>Re-analysis</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><Link to={`/screening/${r.id}`}>{r.id}</Link></td>
                  <td><Link to={`/screening/${r.id}`}>{r.candidate_reference}</Link><div className="muted small">{r.resume_filename}</div></td>
                  <td>{r.job_title}<div className="muted small">v{r.criteria_version}</div></td>
                  <td><StatusBadge value={r.status} /></td>
                  <td>{r.evidence_coverage == null ? "—" : `${r.evidence_coverage}%`}</td>
                  <td>{r.validation_flags}</td>
                  <td>{r.decision || "Pending"}</td>
                  <td>{r.reanalysis_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
