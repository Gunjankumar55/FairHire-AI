import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";

export default function ManagerDigest() {
  const { id } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = () =>
    api(`/jobs/${id}/manager-digest`)
      .then((result) => { setData(result); setError(""); })
      .catch((e) => setError(e.message));

  useEffect(() => { load(); }, [id]);

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setNotice("Shortlist overview link copied.");
    } catch {
      setNotice("Copy the address bar link to share this digest.");
    }
  };

  if (!data) return <div className="panel empty">{error || "Loading manager digest…"}</div>;

  return (
    <div>
      <div className="row small" style={{ marginBottom: 10 }}>
        <Link to={`/jobs/${id}`}>← Full pipeline</Link>
      </div>
      <header className="page-head">
        <div>
          <div className="eyebrow">Hiring manager · shortlist overview</div>
          <h1>{data.job.title}</h1>
          <p>
            Evidence summaries for the top {data.candidates.length} shortlisted candidate{data.candidates.length === 1 ? "" : "s"}.
            Recruiters retain responsibility for candidate decisions.
          </p>
        </div>
        <div className="row">
          <button className="btn ghost" onClick={copyLink}>Copy digest link</button>
        </div>
      </header>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}

      {!data.candidates.length && (
        <div className="panel empty">
          No shortlisted candidates yet. The recruiter's shortlists and interview decisions appear here.
        </div>
      )}

      <div className="digest-grid">
        {data.candidates.map((candidate) => (
          <article className="panel digest-card" key={candidate.screening_id}>
            <div className="row space-between">
              <div>
                <h2>{candidate.candidate_label || candidate.candidate_reference}</h2>
                <div className="muted small">{candidate.candidate_reference}</div>
              </div>
              <div className="row">
                <StatusBadge value={candidate.decision} />
              </div>
            </div>

            <div className="digest-stats">
              <div><span className="muted small">Evidence coverage</span><strong>{candidate.evidence_coverage == null ? "—" : `${candidate.evidence_coverage}%`}</strong></div>
              <div><span className="muted small">Missing evidence</span><strong>{candidate.missing_evidence}</strong></div>
              <div><span className="muted small">Validation flags</span><strong>{candidate.validation_flags}</strong></div>
            </div>

            <div className="digest-strengths">
              <div className="muted small">Strongest cited evidence</div>
              {!candidate.strengths.length && <p className="muted small">No positive evidence was cited for the approved criteria.</p>}
              {candidate.strengths.map((strength, index) => (
                <div className="digest-evidence" key={index}>
                  <strong>{strength.criterion}</strong> <span className={`tag ${strength.status === "matched" ? "mandatory" : "preferred"}`}>{strength.status}</span>
                  <p className="small mb-0">{strength.evidence}</p>
                </div>
              ))}
            </div>

            <p className="muted small">Recruiter rationale: {candidate.decision_rationale || "—"}</p>
            <div className="row">
              <Link className="btn ghost small" to={`/screening/${candidate.screening_id}`}>Open full evidence</Link>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
