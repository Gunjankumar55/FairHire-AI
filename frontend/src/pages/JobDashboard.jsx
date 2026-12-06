import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api.js";
import ActionCard from "../components/ActionCard.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { canApproveCriteria, canCloseJobs, canCommunicateCandidates, canDeleteCandidates, canManageCandidatePortal, canRecordDecision, canRecruit, hasAnyRole } from "../utils/access.js";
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
  const [applicationLinkOpen, setApplicationLinkOpen] = useState(false);
  const [applicationLink, setApplicationLink] = useState("");
  const [applicationLinkExpiresAt, setApplicationLinkExpiresAt] = useState("");
  const [applicationLinkBusy, setApplicationLinkBusy] = useState(false);
  const [applicationLinkDays, setApplicationLinkDays] = useState(7);
  const canCompare = hasAnyRole(user, ["recruiter", "hiring_manager"]);

  const load = () => api(`/jobs/${id}/pipeline`).then(setData).catch((e) => setError(e.message));
  useEffect(() => {
    setComparisonSelection([]);
    setApplicationLinkOpen(false);
    setApplicationLink("");
    setApplicationLinkExpiresAt("");
    setApplicationLinkDays(7);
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

  const selectedApplicationLinkDays = () => {
    const days = Number(applicationLinkDays);
    if (!Number.isInteger(days) || days < 1 || days > 365) {
      setError("Choose a link validity from 1 to 365 days.");
      setNotice("");
      return null;
    }
    return days;
  };

  const toggleApplicationLink = async () => {
    if (applicationLinkOpen) {
      setApplicationLinkOpen(false);
      return;
    }
    setError(""); setNotice(""); setApplicationLinkBusy(true);
    try {
      const result = await api(`/jobs/${id}/application-link`);
      if (result.active) {
        setApplicationLink(result.url);
        setApplicationLinkExpiresAt(result.expires_at);
        setApplicationLinkDays(result.expires_in_days);
      } else {
        setApplicationLink("");
        setApplicationLinkExpiresAt("");
        setApplicationLinkDays(7);
      }
      setApplicationLinkOpen(true);
    } catch (e) {
      setError(e.message);
    } finally {
      setApplicationLinkBusy(false);
    }
  };

  const createApplicationLink = async () => {
    const days = selectedApplicationLinkDays();
    if (days === null) return;
    setError(""); setNotice(""); setApplicationLinkBusy(true);
    try {
      const result = await api(`/jobs/${id}/application-link`, {
        method: "POST",
        body: { expires_in_days: days },
      });
      setApplicationLink(result.url);
      setApplicationLinkExpiresAt(result.expires_at);
      setApplicationLinkDays(result.expires_in_days);
      setNotice(result.reused
        ? `Application link is already active. It expires ${new Date(result.expires_at).toLocaleString()}.`
        : `Application link created. It expires ${new Date(result.expires_at).toLocaleString()}.`);
    } catch (e) {
      setError(e.message);
    } finally {
      setApplicationLinkBusy(false);
    }
  };

  const copyApplicationLink = async () => {
    try {
      await navigator.clipboard.writeText(applicationLink);
      setNotice("Application link copied to the clipboard.");
    } catch {
      setNotice("Copy failed — select the link and copy it manually.");
    }
  };

  const updateApplicationLinkExpiry = async () => {
    const days = selectedApplicationLinkDays();
    if (days === null) return;
    setError(""); setNotice(""); setApplicationLinkBusy(true);
    try {
      const result = await api(`/jobs/${id}/application-link`, {
        method: "PATCH",
        body: { expires_in_days: days },
      });
      setApplicationLinkExpiresAt(result.expires_at);
      setApplicationLinkDays(result.expires_in_days);
      setNotice(`Application link validity updated to ${result.expires_in_days} day${result.expires_in_days === 1 ? "" : "s"}.`);
    } catch (e) {
      setError(e.message);
    } finally {
      setApplicationLinkBusy(false);
    }
  };

  const closeApplicationLink = async () => {
    if (!window.confirm("Close this application link?\n\nCandidates will no longer be able to apply using it. Existing applications are not affected.")) return;
    setError(""); setNotice(""); setApplicationLinkBusy(true);
    try {
      await api(`/jobs/${id}/application-link`, { method: "DELETE" });
      setApplicationLink("");
      setApplicationLinkExpiresAt("");
      setNotice("Application link closed. Create a new link when you want to accept more applications.");
    } catch (e) {
      setError(e.message);
    } finally {
      setApplicationLinkBusy(false);
    }
  };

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

  const approveJobCriteria = async () => {
    setError(""); setNotice(""); setBusy(true);
    try {
      const approved = await api(`/jobs/${id}/approve`, { method: "POST" });
      setNotice(`Criteria for "${approved.title}" approved. Screening can now start.`);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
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
            Job v{job.version} · <StatusBadge value={job.approval_status} /> ·{" "}
            {job.status === "closed" && <><StatusBadge value="closed" /> · </>}
            {data.total_candidates} candidate{data.total_candidates === 1 ? "" : "s"} in this pipeline
          </p>
        </div>
        <div className="row">
          <Link className="btn ghost" to={`/jobs/${job.id}/board`}>Board view</Link>
          {canApproveCriteria(user) && job.approval_status !== "approved" && (
            <button className="btn" disabled={busy} onClick={approveJobCriteria}>
              {busy ? "Approving…" : "Approve job criteria"}
            </button>
          )}
          {canCloseJobs(user) && (
            <button className="btn ghost" onClick={toggleJobStatus}>
              {job.status === "closed" ? "Reopen job" : "Close job"}
            </button>
          )}
          {canManageCandidatePortal(user) && job.approval_status === "approved" && job.status !== "closed" && (
            <button
              className="btn ghost"
              disabled={applicationLinkBusy}
              aria-expanded={applicationLinkOpen}
              aria-controls="application-link-panel"
              onClick={toggleApplicationLink}
            >
              {applicationLinkBusy ? "Loading…" : "Application link"}
            </button>
          )}
          <Link className="btn ghost" to="/jobs">Job settings</Link>
          {canRecruit(user) && <Link className="btn" to={`/candidates?job=${job.id}`}>Add candidates</Link>}
        </div>
      </header>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}
      {applicationLinkOpen && (
        <section className="panel application-link-panel" id="application-link-panel">
          <div className="row space-between application-link-head">
            <div>
              <strong>Public candidate application link</strong>
              <p className="muted small mb-0">
                {applicationLink
                  ? "This link stays the same every time you open it. Candidates can apply without a FairHire login."
                  : "Choose how long the link should remain valid before creating and sharing it."}
              </p>
            </div>
            <button
              type="button"
              className="application-link-dismiss"
              aria-label="Close application link panel"
              title="Close"
              onClick={() => setApplicationLinkOpen(false)}
            >
              ×
            </button>
          </div>
          {applicationLink ? (
            <>
              <div className="application-link-row">
                <input readOnly value={applicationLink} onFocus={(e) => e.target.select()} />
                <button className="btn ghost small" onClick={copyApplicationLink}>Copy</button>
                <a className="btn small" href={applicationLink} target="_blank" rel="noreferrer">Open</a>
                <button
                  type="button"
                  className="btn danger small"
                  disabled={applicationLinkBusy}
                  onClick={closeApplicationLink}
                >
                  Close link
                </button>
              </div>
              <div className="application-link-row">
                <span className="link-days-control">
                  <label htmlFor="application-link-days">Valid for</label>
                  <input
                    id="application-link-days"
                    type="number"
                    min="1"
                    max="365"
                    step="1"
                    value={applicationLinkDays}
                    onChange={(e) => setApplicationLinkDays(e.target.value)}
                  />
                  <span>days</span>
                </span>
                <button className="btn ghost small" disabled={applicationLinkBusy} onClick={updateApplicationLinkExpiry}>
                  {applicationLinkBusy ? "Updating…" : "Update validity"}
                </button>
                {applicationLinkExpiresAt && (
                  <span className="muted small">
                    Expires {new Date(applicationLinkExpiresAt).toLocaleString()}
                  </span>
                )}
              </div>
            </>
          ) : (
            <div className="application-link-row">
              <span className="link-days-control">
                <label htmlFor="application-link-days">Valid for</label>
                <input
                  id="application-link-days"
                  type="number"
                  min="1"
                  max="365"
                  step="1"
                  value={applicationLinkDays}
                  onChange={(e) => setApplicationLinkDays(e.target.value)}
                />
                <span>days</span>
              </span>
              <button className="btn small" disabled={applicationLinkBusy} onClick={createApplicationLink}>
                {applicationLinkBusy ? "Creating…" : "Create application link"}
              </button>
            </div>
          )}
        </section>
      )}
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
        <h2>{job.approval_status === "approved" ? "Approved criteria" : "Criteria to be approved"}</h2>
        {job.description && <p className="muted">{job.description}</p>}
        <dl className="facts job-review-facts">
          <div><dt>Responsibilities</dt><dd>{job.responsibilities || "Not specified."}</dd></div>
          <div><dt>Required skills</dt><dd>{job.required_skills || "Not specified."}</dd></div>
          <div><dt>Preferred skills</dt><dd>{job.preferred_skills || "Not specified."}</dd></div>
          <div><dt>Experience requirements</dt><dd>{job.experience_requirements || "Not specified."}</dd></div>
          <div><dt>Certifications</dt><dd>{job.certifications || "Not specified."}</dd></div>
        </dl>
        <ol className="criteria-list numbered">
          {criteria.map((c) => (
            <li key={c.id}>
              <strong>{c.name}</strong> <span className={`tag ${c.type}`}>{c.type}</span>
              <div className="muted small">{c.description || "No measurable description."} · weight {c.weight}</div>
            </li>
          ))}
        </ol>
        <p className="muted small mb-0">
          Job-detail edits increment the minor version and keep criteria approval. Criteria edits
          increment the major version and require hiring-manager approval again.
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
