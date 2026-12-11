import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fetchBlob } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";
import { canRecordDecision, canRecruit, hasAnyRole, hasRole } from "../utils/access.js";
import { candidateReference } from "../utils/formatDate.js";

export default function Dashboard({ user }) {
  const [stats, setStats] = useState(null);
  const [screenings, setScreenings] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [error, setError] = useState("");
  const [pendingLetterApprovals, setPendingLetterApprovals] = useState(null);
  const [approvalsError, setApprovalsError] = useState("");
  const [hrNotifications, setHrNotifications] = useState([]);

  useEffect(() => {
    Promise.all([api("/dashboard"), api("/screenings"), api("/jobs")])
      .then(([s, rows, jobRows]) => {
        setStats(s);
        setScreenings(rows);
        setJobs(jobRows);
      })
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (!hasAnyRole(user, ["hiring_manager", "system_admin"])) return;
    api("/hr/approvals")
      .then(setPendingLetterApprovals)
      .catch((e) => setApprovalsError(e.message));
  }, [user]);

  useEffect(() => {
    if (!hasRole(user, "hr_operations")) return;
    api("/hr/notifications").then(setHrNotifications).catch(() => setHrNotifications([]));
  }, [user]);

  const awaiting = screenings.filter((s) => s.stage === "awaiting_review");
  const attention = screenings.filter((s) => s.stage === "manual_review");
  const byJob = (jobId) => screenings.filter((s) => s.job_id === jobId);
  const recent = screenings.slice(0, 6);
  const firstName = (user?.name || "there").split(" ")[0];
  const isAdmin = hasRole(user, "system_admin");
  const letterApprovalRequests = (pendingLetterApprovals || []).flatMap((row) => [
    ...(row.offer.status === "pending_approval"
      ? [{ key: `offer-${row.id}`, candidate: row.candidate_label, job: row.job_title, kind: "Offer letter", subject: row.offer.subject, urgency: row.approval_urgency }]
      : []),
    ...(row.onboarding.joining_letter_status === "pending_approval"
      ? [{ key: `joining-${row.id}`, candidate: row.candidate_label, job: row.job_title, kind: "Joining letter", subject: row.onboarding.joining_subject, urgency: row.approval_urgency }]
      : []),
  ]);

  const exportMyActivity = async () => {
    try {
      const blob = await fetchBlob("/audit-logs/export?mine=true");
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `fairhire-my-activity-${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setError(e.message); }
  };

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Good to see you, {firstName}</h1>
          <p>
            A calm view of every open role, candidate and decision. The AI prepares evidence;
            your team makes the call.
          </p>
        </div>
        <div className="row">
          {isAdmin && <Link className="btn ghost" to="/how-it-works">How it works</Link>}
          {!isAdmin && <button className="btn ghost" onClick={exportMyActivity}>Export my activity</button>}
          {canRecruit(user) && <Link className="btn" to="/candidates">Upload resumes</Link>}
        </div>
      </header>

      {error && <div className="alert error">{error}</div>}

      <div className="stat-grid">
        <div className="stat-card">
          <div className="stat-value">{stats ? stats.active_jobs : "—"}</div>
          <div className="stat-label">Open jobs</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{stats ? stats.resumes_uploaded : "—"}</div>
          <div className="stat-label">Resumes uploaded</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{stats ? stats.awaiting_review : "—"}</div>
          <div className="stat-label">Awaiting human review</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{stats ? stats.human_decisions : "—"}</div>
          <div className="stat-label">Human decisions recorded</div>
        </div>
      </div>

      {!!hrNotifications.length && (
        <div className="alert warn hr-highlight" role="status">
          <strong>
            {hrNotifications.length} recruiter hand-off{hrNotifications.length === 1 ? "" : "s"} waiting for HR.
          </strong>{" "}
          {hrNotifications[0].candidate_label} · {hrNotifications[0].job_title} —{" "}
          {hrNotifications[0].message || hrNotifications[0].kind.replaceAll("_", " ")}.{" "}
          <Link to="/hr">Open HR Operations →</Link>
        </div>
      )}

      {!!awaiting.length && (
        <div className="alert info">
          <strong>{awaiting.length} candidate{awaiting.length === 1 ? "" : "s"} need a human decision.</strong>{" "}
          {canRecordDecision(user)
            ? "Open a candidate to inspect the cited evidence and record the final decision."
            : "The recruiter records the decision; you can still inspect every cited source."}{" "}
          <Link to="/screening">View screening runs →</Link>
        </div>
      )}

      {!!attention.length && (
        <div className="alert warn">
          <strong>{attention.length} screening run{attention.length === 1 ? "" : "s"} need attention.</strong>{" "}
          A workflow stage did not complete; the recruiter must inspect the failure and record an
          accountable manual decision. <Link to="/screening">Open screening runs →</Link>
        </div>
      )}

      {hasAnyRole(user, ["hiring_manager", "system_admin"]) && (
        <section className="panel">
          <div className="panel-head">
            <div>
              <div className="row" style={{ gap: 8 }}>
                <h2>Letter requests for your approval</h2>
                <span className={`badge ${letterApprovalRequests.length ? "red" : "green"}`}>
                  {letterApprovalRequests.length
                    ? `${letterApprovalRequests.length} waiting`
                    : "All clear"}
                </span>
              </div>
              <p className="muted small mb-0">HR-prepared offer and joining letters appear here for your review.</p>
            </div>
            <Link to="/hr/approvals" className="btn ghost small">Open approvals</Link>
          </div>
          {approvalsError && <div className="alert error">{approvalsError}</div>}
          {!approvalsError && pendingLetterApprovals === null && <div className="empty">Loading approval requests…</div>}
          {!approvalsError && pendingLetterApprovals !== null && !letterApprovalRequests.length && (
            <div className="empty">No letter requests are waiting for your approval.</div>
          )}
          {!!letterApprovalRequests.length && (
            <ul className="plain-list">
              {letterApprovalRequests.map((request) => (
                <li key={request.key} className={`approval-request urgency-${request.urgency?.tone || "green"}`}>
                  <div>
                    <strong>{request.kind}</strong> · {request.candidate} · {request.job}
                    {request.subject && <div className="muted small">{request.subject}</div>}
                  </div>
                  <span className={`badge ${request.urgency?.tone || "green"}`}>
                    {request.urgency?.label || "New"}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Jobs at a glance</h2>
            <p className="muted small mb-0">Each job has its own pipeline with every candidate and decision.</p>
          </div>
          <Link to="/jobs" className="link">All jobs →</Link>
        </div>
        {!jobs.length && (
          <div className="empty">
            No jobs yet. <Link to="/jobs">Create the first job</Link> and ask a hiring manager to approve its criteria.
          </div>
        )}
        <div className="job-grid">
          {jobs.slice(0, 4).map((job) => {
            const runs = byJob(job.id);
            const pending = runs.filter((r) => r.stage === "awaiting_review").length;
            const attention = runs.filter((r) => r.stage === "manual_review").length;
            const decided = runs.filter((r) => ["shortlist", "interview", "selected", "hold", "reject"].includes(r.stage)).length;
            return (
              <article className="job-card" key={job.id}>
                <div className="row space-between">
                  <h3><Link to={`/jobs/${job.id}`}>{job.title}</Link></h3>
                  <StatusBadge value={job.approval_status} />
                </div>
                <div className="job-meta">Job v{job.version} · {job.criteria.length} criteria</div>
                <div className="row small">
                  <span className="pill">{runs.length} candidate{runs.length === 1 ? "" : "s"}</span>
                  <span className="pill">{pending} awaiting review</span>
                  {attention > 0 && <span className="pill">{attention} need attention</span>}
                  <span className="pill">{decided} decided</span>
                </div>
                <div className="job-actions">
                  <Link className="btn ghost small" to={`/jobs/${job.id}`}>Open pipeline</Link>
                  <Link className="btn ghost small" to={`/candidates?job=${job.id}`}>Add candidates</Link>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Recent screening runs</h2>
          <Link to="/screening" className="link">View all →</Link>
        </div>
        {!recent.length && (
          <div className="empty">
            No screening runs yet. Upload a resume against an approved job to start.
          </div>
        )}
        {!!recent.length && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Candidate</th><th>Job</th><th>Stage</th><th>Evidence</th><th>Decision</th></tr>
              </thead>
              <tbody>
                {recent.map((s) => (
                  <tr key={s.id}>
                    <td>
                      <Link to={`/screening/${s.id}`}>{s.candidate_label || s.candidate_reference}</Link>
                      <div className="muted small">Reference {candidateReference(s.candidate_reference)}</div>
                    </td>
                    <td>{s.job_title}</td>
                    <td><StatusBadge value={s.stage} /></td>
                    <td>{s.evidence_coverage == null ? "—" : `${s.evidence_coverage}%`}</td>
                    <td>{s.decision ? <StatusBadge value={s.decision} /> : <span className="muted small">Pending</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {isAdmin && (
        <section className="panel callout">
          <h2>How a decision is made</h2>
          <div className="flow">
            <span>Resume intake</span><i>→</i><span>Chunk + embed</span><i>→</i><span>Top-3 retrieval</span>
            <i>→</i><span>Grounded assessment</span><i>→</i><span>Responsible-AI checks</span>
            <i>→</i><span className="flow-accent">Human review pause</span><i>→</i><span>Report + audit trail</span>
          </div>
          <p className="muted small mb-0">
            A report cannot exist until a person records a decision and a rationale. Missing evidence is
            shown as “Not Evidenced”, never as a negative claim.
          </p>
        </section>
      )}
    </div>
  );
}
