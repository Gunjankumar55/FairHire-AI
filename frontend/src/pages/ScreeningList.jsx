import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";
import { canDeleteCandidates, canRecordDecision, canRecruit } from "../utils/access.js";
import { candidateReference } from "../utils/formatDate.js";

const STAGE_FILTERS = [
  ["all", "All"],
  ["awaiting_review", "Awaiting review"],
  ["manual_review", "Needs attention"],
  ["shortlist", "Shortlist for next round"],
  ["interview", "Interview"],
  ["selected", "Selected"],
  ["hold", "On hold"],
  ["reject", "Rejected"],
];

export default function ScreeningList({ user }) {
  const recruiterAccess = canRecordDecision(user);
  const canAddCandidates = canRecruit(user);
  const canDelete = canDeleteCandidates(user);
  const [rows, setRows] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [error, setError] = useState("");
  const [jobFilter, setJobFilter] = useState("all");
  const [stage, setStage] = useState("all");
  const [query, setQuery] = useState("");

  const load = () =>
    Promise.all([api("/screenings"), api("/jobs")])
      .then(([runs, jobRows]) => { setRows(runs); setJobs(jobRows); })
      .catch((e) => setError(e.message));

  useEffect(() => { load(); }, []);

  const remove = async (run) => {
    const name = run.candidate_label || run.candidate_reference;
    if (!window.confirm(`Delete ${name} from ${run.job_title}?\n\nThis removes the screening run, decision and HR records for this application. The resume stays in the candidate library.`)) return;
    setError("");
    try {
      await api(`/screenings/${run.id}`, { method: "DELETE" });
      load();
    } catch (e) { setError(e.message); }
  };

  const shown = useMemo(() => rows.filter((r) => {
    if (jobFilter !== "all" && String(r.job_id) !== jobFilter) return false;
    if (stage !== "all" && r.stage !== stage) return false;
    if (query) {
      const hay = `${r.candidate_label} ${r.candidate_reference} ${r.job_title}`.toLowerCase();
      if (!hay.includes(query.toLowerCase())) return false;
    }
    return true;
  }), [rows, jobFilter, stage, query]);

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Screening runs</h1>
          <p>
            Open any candidate to see the resume evidence and recorded decision.
            {recruiterAccess ? " You can record the next step from a reviewable run." : " The recruiter records the next step and final decision."}
          </p>
        </div>
        {canAddCandidates && <Link className="btn" to="/candidates">Add candidates</Link>}
      </header>

      {error && <div className="alert error">{error}</div>}

      <section className="panel">
        <div className="row space-between" style={{ marginBottom: 14 }}>
          <div className="row">
            <select value={jobFilter} onChange={(e) => setJobFilter(e.target.value)} style={{ maxWidth: 280 }}>
              <option value="all">All jobs</option>
              {jobs.map((j) => <option key={j.id} value={j.id}>{j.title}</option>)}
            </select>
            <input className="search" placeholder="Search candidate or job…" value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>
          <span className="muted small">{shown.length} of {rows.length} runs</span>
        </div>

        <div className="pipeline-filters">
          {STAGE_FILTERS.map(([key, label]) => (
            <button key={key} className={`filter-chip ${stage === key ? "active" : ""}`} onClick={() => setStage(key)}>
              {label}
            </button>
          ))}
        </div>

        {!shown.length && <div className="empty">No screening runs match these filters.</div>}
        {!!shown.length && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Candidate</th><th>Job</th><th>Stage</th><th>Evidence coverage</th>
                  <th>Decision</th><th />
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <Link to={`/screening/${r.id}`}><strong>{r.candidate_label || r.candidate_reference}</strong></Link>
                      <div className="muted small">Reference {candidateReference(r.candidate_reference)}</div>
                    </td>
                    <td>
                      <Link to={`/jobs/${r.job_id}`}>{r.job_title}</Link>
                      <div className="muted small">v{r.criteria_version}</div>
                    </td>
                    <td><StatusBadge value={r.stage} /></td>
                    <td>{r.evidence_coverage == null ? "—" : `${r.evidence_coverage}%`}</td>
                    <td>{r.decision ? <StatusBadge value={r.decision} /> : <span className="muted small">Pending</span>}</td>
                    <td>
                      <div className="row" style={{ gap: 6 }}>
                        <Link className="link" to={`/screening/${r.id}`}>Open →</Link>
                        {canDelete && r.stage !== "screening" && (
                          <button className="btn ghost tiny" onClick={() => remove(r)}>Delete</button>
                        )}
                      </div>
                    </td>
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
