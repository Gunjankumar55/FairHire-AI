import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api.js";
import ActionCard from "../components/ActionCard.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { canCloseJobs, canCommunicateCandidates, canDeleteCandidates, canRecordDecision, canRecruit, hasAnyRole } from "../utils/access.js";
import { DECISION_REASONS, decisionRationale } from "../utils/decisionReasons.js";
import { candidateReference } from "../utils/formatDate.js";

export default function JobDashboard({ user }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [filter, setFilter] = useState("all");
  const [decisionFor, setDecisionFor] = useState(null);
  const [comparisonSelection, setComparisonSelection] = useState([]);
  const [review, setReview] = useState({
    final_decision: "interview",
    reason: DECISION_REASONS[0],
    notes: "",
  });
  const [busy, setBusy] = useState(false);
  const [actionCard, setActionCard] = useState(null);
  const [postDecision, setPostDecision] = useState(null);
  const canCompare = hasAnyRole(user, ["recruiter", "hiring_manager"]);

  const load = () => api(`/jobs/${id}/pipeline`).then(setData).catch((e) => setError(e.message));
  useEffect(() => {
    setComparisonSelection([]);
    load();
  }, [id]);

  const counts = data?.counts || {};
  const candidates = useMemo(() => {
    const rows = data?.candidates || [];
    if (filter === "all") return rows;
    return rows.filter((c) => c.stage === filter);
  }, [data, filter]);
  const selectedCriteriaVersion = data?.candidates.find((candidate) =>
    comparisonSelection.includes(candidate.screening_id)
  )?.criteria_version;

  const compareSelected = () => {
    if (comparisonSelection.length !== 2) return;
    const params = new URLSearchParams();
    comparisonSelection.forEach((screeningId) => params.append("screening_ids", screeningId));
    navigate(`/jobs/${id}/compare?${params.toString()}`);
  };

  const submitDecision = async (screeningId) => {
    setError(""); setNotice(""); setBusy(true);
    try {
      const updated = await api(`/screenings/${screeningId}/review`, {
        method: "POST",
        body: {
          final_decision: review.final_decision,
          rationale: decisionRationale(review.reason, review.notes),
        },
      });
      setNotice("");
      setDecisionFor(null);
      setActionCard(null);
      setPostDecision({
        screeningId,
        candidate: updated.candidate_label || updated.candidate_reference,
        recipient: updated.candidate_email || "",
        decision: updated.human_decision?.final_decision || review.final_decision,
      });
      setReview({
        final_decision: "interview",
        reason: DECISION_REASONS[0],
        notes: "",
      });
      load();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  const toggleJobStatus = async () => {
    if (!data?.job) return;
    const closing = data.job.status !== "closed";
    const message = closing
      ? `Close "${data.job.title}"?\n\nNo new candidates or screenings can be added until it is reopened. Existing candidates and decisions stay available.`
      : `Reopen "${data.job.title}"? New candidates and screenings can be added again.`;
    if (!window.confirm(message)) return;
    setError(""); setNotice("");
    try {
      const updated = await api(`/jobs/${data.job.id}/${closing ? "close" : "reopen"}`, { method: "POST" });
      setNotice(`Job ${updated.status === "closed" ? "closed" : "reopened"}.`);
      load();
    } catch (e) { setError(e.message); }
  };

  const deleteCandidate = async (candidate) => {
    const name = candidate.candidate_label || candidate.candidate_reference;
    if (!window.confirm(`Delete ${name} from this job?\n\nThis removes the screening run, decision and HR records for this application. The resume stays in the candidate library.`)) return;
    setError(""); setNotice("");
    try {
      await api(`/screenings/${candidate.screening_id}`, { method: "DELETE" });
      setNotice(`${name} removed from this job.`);
      load();
    } catch (e) { setError(e.message); }
  };

  const markSelected = async (candidate) => {
    const name = candidate.candidate_label || candidate.candidate_reference;
    if (!window.confirm(`Mark ${name} as selected?\n\nThis records the final "selected" decision and prepares the offer hand-off. The original AI advisory stays unchanged.`)) return;
    setError(""); setNotice(""); setBusy(true);
    try {
      const result = await api(`/screenings/${candidate.screening_id}/board-move`, {
        method: "POST",
        body: {
          column: "offer",
          rationale: `Recruiter marked ${name} as selected after the interview stage.`,
        },
      });
      setNotice(`${name} marked as selected. Offer hand-off is ready.`);
      setPostDecision({
        screeningId: candidate.screening_id,
        candidate: name,
        recipient: result.screening?.candidate_email || candidate.candidate_email || "",
        decision: "selected",
      });
      await load();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  const handoffDecisionToHr = async () => {
    if (!postDecision) return;
    const kind = {
      interview: "schedule_interview",
      shortlist: "contact_candidate",
      selected: "send_offer",
      reject: "contact_candidate",
      hold: "contact_candidate",
    }[postDecision.decision] || "other";
    setError(""); setNotice(""); setBusy(true);
    try {
      await api(`/screenings/${postDecision.screeningId}/delegate-to-hr`, {
        method: "POST",
        body: {
          kind,
          message: `Please follow up with ${postDecision.candidate} after the ${postDecision.decision} decision.`,
          priority: ["interview", "selected"].includes(postDecision.decision) ? "high" : "normal",
        },
      });
      setPostDecision(null);
      setNotice("Candidate handed to HR Operations.");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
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
            {job.status === "closed" && <><StatusBadge value="closed" /> · </>}
            {data.total_candidates} candidate{data.total_candidates === 1 ? "" : "s"} in this pipeline
          </p>
        </div>
        <div className="row">
          <Link className="btn ghost" to={`/jobs/${job.id}/board`}>Board view</Link>
          {canCloseJobs(user) && (
            <button className="btn ghost" onClick={toggleJobStatus}>
              {job.status === "closed" ? "Reopen job" : "Close job"}
            </button>
          )}
          <Link className="btn ghost" to="/jobs">Job settings</Link>
          {canRecruit(user) && <Link className="btn" to={`/candidates?job=${job.id}`}>Add candidates</Link>}
        </div>
      </header>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}
      {postDecision && (
        <section className="panel post-decision-prompt" aria-label="Candidate follow-up">
          <div className="post-decision-summary">
            <span className="post-decision-check" aria-hidden="true">✓</span>
            <div>
              <strong>Decision recorded</strong>
              <p className="muted small mb-0">
                {postDecision.candidate} · {postDecision.decision.replaceAll("_", " ")}
                {" "}— choose a follow-up or continue without one.
              </p>
            </div>
          </div>
          <div className="row post-decision-actions">
            <button className="btn small" disabled={busy} onClick={() => {
              setActionCard(postDecision);
              setPostDecision(null);
            }}>Prepare candidate email</button>
            {canRecordDecision(user) && (
              <button className="btn ghost small" disabled={busy} onClick={handoffDecisionToHr}>
                {busy ? "Handing to HR…" : "Hand to HR"}
              </button>
            )}
            <button className="btn ghost small" disabled={busy} onClick={() => setPostDecision(null)}>
              Not now
            </button>
          </div>
        </section>
      )}

      <div className="pipeline-summary">
        <div className="stage-card"><div className="n">{data.total_candidates}</div><div className="l">Total candidates</div></div>
        <div className="stage-card"><div className="n">{counts.awaiting_review || 0}</div><div className="l">Awaiting review</div></div>
        <div className="stage-card"><div className="n">{counts.manual_review || 0}</div><div className="l">Needs attention</div></div>
        <div className="stage-card"><div className="n">{counts.shortlist || 0}</div><div className="l">Shortlist for next round</div></div>
        <div className="stage-card"><div className="n">{counts.interview || 0}</div><div className="l">Interview</div></div>
        <div className="stage-card"><div className="n">{counts.selected || 0}</div><div className="l">Selected</div></div>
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
          <div className="row">
            {canCompare && (
              <button
                className="btn small"
                disabled={comparisonSelection.length !== 2}
                onClick={compareSelected}
              >
                Compare candidates ({comparisonSelection.length}/2)
              </button>
            )}
            <button className="btn ghost small" onClick={load}>Refresh</button>
          </div>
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
            const canReview = canRecordDecision(user) &&
              ["awaiting_review", "manual_review"].includes(c.stage);
            return (
              <article className="pipeline-row" key={c.screening_id}>
                <div>
                  <div className="candidate-name">
                    <Link to={`/screening/${c.screening_id}`}>{c.candidate_label || c.candidate_reference}</Link>
                  </div>
                  <div className="candidate-sub">
                    Reference {candidateReference(c.candidate_reference)}
                  </div>
                </div>

                <div className="pipeline-status">
                  <span className="muted small">Current status:</span>
                  <StatusBadge value={c.stage} />
                </div>

                <div className="pipeline-decision">
                  <div className="muted small">Evidence coverage</div>
                  <strong>{c.evidence_coverage == null ? "—" : `${c.evidence_coverage}%`}</strong>
                </div>

                <div className="pipeline-actions row">
                  <Link className="btn ghost small pipeline-open-action" to={`/screening/${c.screening_id}`}>Open</Link>
                  {canCommunicateCandidates(user) && c.decision && (
                    <button
                      className="btn ghost small"
                      onClick={() => setActionCard({
                        screeningId: c.screening_id,
                        candidate: c.candidate_label || c.candidate_reference,
                        recipient: c.candidate_email || "",
                        decision: c.decision,
                      })}
                    >
                      Contact
                    </button>
                  )}
                  {canReview && (
                    <button
                      className="btn small pipeline-final-action"
                      onClick={() => {
                        setDecisionFor(decisionFor === c.screening_id ? null : c.screening_id);
                        setReview({
                          final_decision: "interview",
                          reason: DECISION_REASONS[0],
                          notes: "",
                        });
                      }}
                    >
                      {decisionFor === c.screening_id ? "Close" : "Final decision"}
                    </button>
                  )}
                  {canRecordDecision(user) && c.stage === "interview" && (
                    <button
                      className="btn small pipeline-select-action"
                      disabled={busy}
                      onClick={() => markSelected(c)}
                    >
                      Mark selected
                    </button>
                  )}
                  {canDeleteCandidates(user) && c.stage !== "screening" && (
                    <button
                      className="btn ghost small"
                      onClick={() => deleteCandidate(c)}
                    >
                      Delete
                    </button>
                  )}
                  {canCompare && (
                    <label
                      className="comparison-select pipeline-compare-action"
                      title={!c.assessments_available ? "Comparison is available after screening is complete." : undefined}
                    >
                      <input
                        type="checkbox"
                        checked={comparisonSelection.includes(c.screening_id)}
                        disabled={
                          !c.assessments_available ||
                          (comparisonSelection.length >= 2 && !comparisonSelection.includes(c.screening_id)) ||
                          (comparisonSelection.length > 0 &&
                            c.criteria_version !== selectedCriteriaVersion &&
                            !comparisonSelection.includes(c.screening_id))
                        }
                        onChange={(event) => {
                          setComparisonSelection((selected) => event.target.checked
                            ? [...selected, c.screening_id]
                            : selected.filter((screeningId) => screeningId !== c.screening_id));
                        }}
                        aria-label={`Select ${c.candidate_label || c.candidate_reference} for comparison`}
                      />
                      Compare
                    </label>
                  )}
                </div>

                {decisionFor === c.screening_id && (
                  <div className="decision-inline" style={{ gridColumn: "1 / -1" }}>
                    <div className="grid-2">
                      <label>Final decision
                        <select value={review.final_decision} onChange={(e) => setReview({ ...review, final_decision: e.target.value })}>
                          <option value="shortlist">Shortlist for next round</option>
                          <option value="interview">Interview</option>
                          <option value="selected">Selected</option>
                          <option value="hold">On hold</option>
                          <option value="reject">Reject</option>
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

      {actionCard && (
        <ActionCard
          screeningId={actionCard.screeningId}
          candidate={actionCard.candidate}
          recipient={actionCard.recipient}
          decision={actionCard.decision}
          canAssignToHr={canRecordDecision(user)}
          onClose={() => setActionCard(null)}
          onDone={() => { setActionCard(null); load(); }}
        />
      )}
    </div>
  );
}
