import React, { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";
import ProfileLinks from "../components/ProfileLinks.jsx";
import { canRecordDecision, canRecruit } from "../utils/access.js";
import { DECISION_REASONS, decisionRationale } from "../utils/decisionReasons.js";
import { candidateReference } from "../utils/formatDate.js";

const PHASES = ["Evidence assessment", "Human review", "Assessment step", "Final decision"];

function phaseFor(stage) {
  if (stage === "screening") return 0;
  if (stage === "awaiting_review" || stage === "manual_review") return 1;
  if (stage === "assessment") return 2;
  return 3;
}

export default function JobDashboard({ user }) {
  const { id } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [filter, setFilter] = useState("all");
  const [decisionFor, setDecisionFor] = useState(null);
  const [assessmentFor, setAssessmentFor] = useState(null);
  const [assessmentNotes, setAssessmentNotes] = useState("");
  const [review, setReview] = useState({
    final_decision: "interview",
    action: "accept",
    reason: DECISION_REASONS[0],
    notes: "",
  });
  const [busy, setBusy] = useState(false);

  const load = () => api(`/jobs/${id}/pipeline`).then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [id]);

  const counts = data?.counts || {};
  const candidates = useMemo(() => {
    const rows = data?.candidates || [];
    if (filter === "all") return rows;
    return rows.filter((c) => c.stage === filter);
  }, [data, filter]);

  const submitDecision = async (screeningId) => {
    setError(""); setNotice(""); setBusy(true);
    try {
      await api(`/screenings/${screeningId}/review`, {
        method: "POST",
        body: {
          action: review.action,
          final_decision: review.final_decision,
          rationale: decisionRationale(review.reason, review.notes),
        },
      });
      setNotice("Human decision recorded. The report is now available.");
      setDecisionFor(null);
      setReview({
        final_decision: "interview",
        action: "accept",
        reason: DECISION_REASONS[0],
        notes: "",
      });
      load();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  const recordAssessment = async (screeningId) => {
    setError(""); setNotice(""); setBusy(true);
    try {
      await api(`/screenings/${screeningId}/assessment`, {
        method: "POST",
        body: { notes: assessmentNotes },
      });
      setNotice("Assessment step recorded. No test or message was sent by FairHire.");
      setAssessmentFor(null);
      setAssessmentNotes("");
      await load();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  if (!data) {
    return <div className="panel empty">{error || "Loading job pipeline…"}</div>;
  }

  const { job, criteria } = data;

  return (
    <div>
      <div className="row small" style={{ marginBottom: 10 }}>
        <Link to="/jobs">← All jobs</Link>
      </div>
      <header className="page-head">
        <div>
          <h1>{job.title}</h1>
          <p>
            Criteria v{job.version} · <StatusBadge value={job.approval_status} /> ·{" "}
            {data.total_candidates} candidate{data.total_candidates === 1 ? "" : "s"} in this pipeline
          </p>
        </div>
        <div className="row">
          <Link className="btn ghost" to="/jobs">Job settings</Link>
          {canRecruit(user) && <Link className="btn" to={`/candidates?job=${job.id}`}>Add candidates</Link>}
        </div>
      </header>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}

      <div className="pipeline-summary">
        <div className="stage-card"><div className="n">{data.total_candidates}</div><div className="l">Total candidates</div></div>
        <div className="stage-card"><div className="n">{counts.awaiting_review || 0}</div><div className="l">Awaiting review</div></div>
        <div className="stage-card"><div className="n">{counts.manual_review || 0}</div><div className="l">Needs attention</div></div>
        <div className="stage-card"><div className="n">{counts.assessment || 0}</div><div className="l">Assessment given</div></div>
        <div className="stage-card"><div className="n">{counts.shortlist || 0}</div><div className="l">Shortlist for next round</div></div>
        <div className="stage-card"><div className="n">{counts.interview || 0}</div><div className="l">Interview</div></div>
        <div className="stage-card"><div className="n">{counts.hold || 0}</div><div className="l">On hold</div></div>
        <div className="stage-card"><div className="n">{counts.reject || 0}</div><div className="l">Rejected</div></div>
      </div>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Candidate pipeline</h2>
            <p className="muted small mb-0">
              Every candidate, every stage. A human decision is required before a report is produced.
            </p>
          </div>
          <button className="btn ghost small" onClick={load}>Refresh</button>
        </div>

        <div className="pipeline-filters">
          <button className={`filter-chip ${filter === "all" ? "active" : ""}`} onClick={() => setFilter("all")}>
            All ({data.total_candidates})
          </button>
          {data.stages.filter((s) => s.key !== "screening").map((s) => (
            <button key={s.key} className={`filter-chip ${filter === s.key ? "active" : ""}`} onClick={() => setFilter(s.key)}>
              {s.label} ({counts[s.key] || 0})
            </button>
          ))}
        </div>

        {!candidates.length && (
          <div className="empty">
            {data.total_candidates
              ? "No candidates in this stage."
              : "No candidates yet. Upload one or more resumes to start this pipeline."}
          </div>
        )}

        <div className="pipeline-list">
          {candidates.map((c) => {
            const phase = phaseFor(c.stage);
            const decided = ["shortlist", "interview", "hold", "reject"].includes(c.stage);
            const canReview = canRecordDecision(user) &&
              ["awaiting_review", "manual_review", "assessment"].includes(c.stage);
            return (
              <article className="pipeline-row" key={c.screening_id}>
                <div>
                  <div className="candidate-name">
                    <Link to={`/screening/${c.screening_id}`}>{c.candidate_label || c.candidate_reference}</Link>
                  </div>
                  <div className="candidate-sub">
                    Reference {candidateReference(c.candidate_reference)} · {c.resume_filename}
                  </div>
                  <div style={{ marginTop: 8 }}>
                    <ProfileLinks links={c.links} compact />
                  </div>
                </div>

                <div>
                  <div className="stage-track">
                    {PHASES.map((label, i) => (
                      <div
                        key={label}
                        className={`stage-step ${i < phase ? "done" : ""} ${i === phase ? (c.stage === "manual_review" ? "attention" : decided ? "decision" : "current") : ""}`}
                      >
                        <div className="stage-bar" />
                        <div className="stage-caption">{label}</div>
                      </div>
                    ))}
                  </div>
                  <div style={{ marginTop: 8 }}>
                    <StatusBadge value={c.stage} />
                    {c.pipeline_stage_note && (
                      <div className="muted small" style={{ marginTop: 4 }}>{c.pipeline_stage_note}</div>
                    )}
                  </div>
                </div>

                <div className="pipeline-decision">
                  <div className="muted small">Evidence coverage</div>
                  <strong>{c.evidence_coverage == null ? "—" : `${c.evidence_coverage}%`}</strong>
                  {decided ? (
                    <div style={{ marginTop: 6 }}>
                      <div className="muted small">Decision by {c.reviewer_name || "the recruiter"}</div>
                      {c.decision_rationale && (
                        <div className="muted small" title={c.decision_rationale}>
                          “{c.decision_rationale.slice(0, 90)}{c.decision_rationale.length > 90 ? "…" : ""}”
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="muted small" style={{ marginTop: 6 }}>No human decision yet</div>
                  )}
                </div>

                <div className="pipeline-actions row">
                  <Link className="btn ghost small" to={`/screening/${c.screening_id}`}>Open</Link>
                  {canReview && (
                    <button
                      className="btn small"
                      onClick={() => {
                        setDecisionFor(decisionFor === c.screening_id ? null : c.screening_id);
                        setReview({
                          final_decision: "interview",
                          action: "accept",
                          reason: DECISION_REASONS[0],
                          notes: "",
                        });
                      }}
                    >
                      {decisionFor === c.screening_id ? "Close" : "Final decision"}
                    </button>
                  )}
                  {canRecruit(user) && c.stage === "awaiting_review" && (
                    <button
                      className="btn ghost small"
                      onClick={() => {
                        setAssessmentFor(assessmentFor === c.screening_id ? null : c.screening_id);
                        setAssessmentNotes("");
                      }}
                    >
                      {assessmentFor === c.screening_id ? "Close" : "Give assessment"}
                    </button>
                  )}
                </div>

                {assessmentFor === c.screening_id && (
                  <div className="decision-inline" style={{ gridColumn: "1 / -1" }}>
                    <h3>Record an assessment step</h3>
                    <p className="muted small">
                      This records an assessment given outside FairHire. It does not send a test or message.
                    </p>
                    <label>Assessment details
                      <textarea
                        rows={2}
                        value={assessmentNotes}
                        onChange={(e) => setAssessmentNotes(e.target.value)}
                        placeholder="For example: coding assessment sent on 12 June; due date 16 June."
                      />
                    </label>
                    <button
                      className="btn"
                      disabled={busy || !assessmentNotes.trim()}
                      onClick={() => recordAssessment(c.screening_id)}
                    >
                      {busy ? "Recording…" : "Mark assessment given"}
                    </button>
                  </div>
                )}

                {decisionFor === c.screening_id && (
                  <div className="decision-inline" style={{ gridColumn: "1 / -1" }}>
                    <div className="grid-2">
                      <label>Final decision
                        <select value={review.final_decision} onChange={(e) => setReview({ ...review, final_decision: e.target.value })}>
                          <option value="shortlist">Shortlist for next round</option>
                          <option value="interview">Interview</option>
                          <option value="hold">On hold</option>
                          <option value="reject">Reject</option>
                        </select>
                      </label>
                      <label>How you used the AI advice
                        <select value={review.action} onChange={(e) => setReview({ ...review, action: e.target.value })}>
                          <option value="accept">Agreed with the advisory</option>
                          <option value="override">Changed the advisory</option>
                        </select>
                      </label>
                    </div>
                    <label>Reason for this decision
                      <select value={review.reason} onChange={(e) => setReview({ ...review, reason: e.target.value })}>
                        {DECISION_REASONS.map((reason) => <option key={reason} value={reason}>{reason}</option>)}
                      </select>
                    </label>
                      <label>Additional notes (optional)
                      <textarea
                        rows={3}
                        value={review.notes}
                        onChange={(e) => setReview({ ...review, notes: e.target.value })}
                        placeholder="Add a short note if useful."
                      />
                    </label>
                    <div className="row">
                      <button
                        className="btn"
                        disabled={busy || !review.reason}
                        onClick={() => submitDecision(c.screening_id)}
                      >
                        {busy ? "Recording…" : "Record final decision"}
                      </button>
                      <Link className="btn ghost" to={`/screening/${c.screening_id}`}>Open full evidence view</Link>
                    </div>
                    <p className="muted small mb-0">
                      Your identity comes from the validated token. The original AI advisory is preserved
                      and any override is visible in the report.
                    </p>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      </section>

      <div className="two-col">
        <section className="panel">
          <h2>Approved criteria</h2>
          {job.description && <p className="muted">{job.description}</p>}
          <ol className="criteria-list numbered">
            {criteria.map((c) => (
              <li key={c.id}>
                <strong>{c.name}</strong> <span className={`tag ${c.type}`}>{c.type}</span>
                <div className="muted small">{c.description || "No measurable description."} · weight {c.weight}</div>
              </li>
            ))}
          </ol>
          <p className="muted small mb-0">
            The pipeline always uses this approved criteria version. Editing criteria creates a new
            version and clears the approval.
          </p>
        </section>

        <section className="panel">
          <h2>What the pipeline means</h2>
          <ul className="plain-list">
            <li><strong>Screening &amp; AI assessment</strong> — the resume is parsed, chunked and searched; the model proposes evidence only.</li>
            <li><strong>Human review</strong> — the workflow pauses so the recruiter can read the cited resume evidence and any attention notes.</li>
            <li><strong>Assessment step</strong> — the recruiter may record that an assessment was given externally; FairHire does not send one.</li>
            <li><strong>Final decision</strong> — the recruiter records shortlist for next round, interview, hold or reject with a mandatory rationale.</li>
          </ul>
          <div className="callout-note">
            <strong>No automatic rejection.</strong> “Not Evidenced” means the resume did not contain the
            evidence; it is not a claim that the candidate lacks the skill. HR Compliance reviews
            fairness and governance, while the recruiter remains responsible for the final decision.
          </div>
        </section>
      </div>
    </div>
  );
}
