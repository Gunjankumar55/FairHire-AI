import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";
import { formatIST } from "../utils/formatDate.js";

const EMPTY_TEMPLATES = {
  offer: { subject_template: "", body_template: "", available_fields: [] },
  joining: { subject_template: "", body_template: "", available_fields: [] },
};

function localDateTime(value) {
  if (!value) return "";
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function Metric({ label, value }) {
  return <div className="stat-card"><div className="stat-value">{value ?? 0}</div><div className="stat-label">{label}</div></div>;
}

export default function HROperations({ approvalsOnly = false }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const [activeView, setActiveView] = useState(
    () => searchParams.get("view") === "governance" ? "governance" : "operations"
  );
  const [data, setData] = useState(null);
  const [governanceData, setGovernanceData] = useState(null);
  const [governanceError, setGovernanceError] = useState("");
  const [cases, setCases] = useState([]);
  const [approvalsLoading, setApprovalsLoading] = useState(approvalsOnly);
  const [caseId, setCaseId] = useState(null);
  const casePanelRef = useRef(null);
  const [templates, setTemplates] = useState(EMPTY_TEMPLATES);
  const [templateKind, setTemplateKind] = useState("offer");
  const [templateDraft, setTemplateDraft] = useState(EMPTY_TEMPLATES.offer);
  const [email, setEmail] = useState("");
  const [interview, setInterview] = useState({
    scheduled_at: "", mode: "video", interviewer: "", recipient: "",
  });
  const [offerTerms, setOfferTerms] = useState({
    start_date: "", employment_type: "Full-time", location: "", compensation: "",
  });
  const [offerDraft, setOfferDraft] = useState(null);
  const [joiningDraft, setJoiningDraft] = useState(null);
  const [onboarding, setOnboarding] = useState({
    offer_response: "pending",
    background_status: "not_started",
    bank_details_received: false,
    joining_date: "",
  });
  const [documentEdits, setDocumentEdits] = useState({});
  const [approvalNotes, setApprovalNotes] = useState({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");

  const selectedCase = useMemo(
    () => caseId == null ? null : cases.find((row) => row.id === caseId) || null,
    [cases, caseId]
  );
  const interviewCases = cases.filter((row) => row.application_status === "interview");
  const pendingInterviews = interviewCases.filter((row) =>
    !row.interview?.invitation_sent_at
  );
  const pendingProcessing = cases.filter((row) =>
    ["selected", "onboarding"].includes(row.application_status)
  );
  const savedInterview = selectedCase?.interview;
  const interviewScheduleSaved = Boolean(
    savedInterview?.scheduled_at &&
    interview.scheduled_at &&
    Date.parse(savedInterview.scheduled_at) === Date.parse(interview.scheduled_at) &&
    savedInterview.mode === interview.mode &&
    savedInterview.interviewer === interview.interviewer.trim() &&
    savedInterview.recipient === interview.recipient.trim()
  );
  const invitationBlockers = [
    !interviewScheduleSaved && "Save the current schedule before sending.",
  ].filter(Boolean);

  const load = async () => {
    setError("");
    if (approvalsOnly) setApprovalsLoading(true);
    try {
      if (approvalsOnly) {
        setCases(await api("/hr/approvals"));
      } else {
        const [dashboard, templateRows] = await Promise.all([
          api("/hr/dashboard"),
          api("/hr/templates"),
        ]);
        setData(dashboard);
        setCases(dashboard.cases);
        setTemplates(templateRows);
        api("/compliance/dashboard")
          .then((governance) => {
            setGovernanceData(governance);
            setGovernanceError("");
          })
          .catch((e) => setGovernanceError(e.message));
      }
    } catch (e) {
      setError(e.message);
    } finally {
      if (approvalsOnly) setApprovalsLoading(false);
    }
  };

  useEffect(() => { load(); }, [approvalsOnly]);
  useEffect(() => {
    if (!selectedCase) return;
    setEmail(selectedCase.candidate_email || "");
    setInterview({
      scheduled_at: localDateTime(selectedCase.interview?.scheduled_at),
      mode: selectedCase.interview?.mode || "video",
      interviewer: selectedCase.interview?.interviewer || "",
      recipient: selectedCase.interview?.recipient || selectedCase.candidate_email || "",
    });
    setOfferTerms({
      start_date: selectedCase.offer?.start_date || "",
      employment_type: selectedCase.offer?.employment_type || "Full-time",
      location: selectedCase.offer?.location || "",
      compensation: selectedCase.offer?.compensation || "",
    });
    setOfferDraft(selectedCase.offer?.subject && selectedCase.offer?.body
      ? { subject: selectedCase.offer.subject, body: selectedCase.offer.body }
      : null);
    setJoiningDraft(selectedCase.onboarding?.joining_subject && selectedCase.onboarding?.joining_body
      ? {
          subject: selectedCase.onboarding.joining_subject,
          body: selectedCase.onboarding.joining_body,
        }
      : null);
    setOnboarding({
      offer_response: selectedCase.offer?.response || "pending",
      background_status: selectedCase.onboarding?.background_status || "not_started",
      bank_details_received: selectedCase.onboarding?.bank_details_received || false,
      joining_date: selectedCase.onboarding?.joining_date || "",
    });
  }, [selectedCase?.id]);

  useEffect(() => {
    if (caseId != null) {
      casePanelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [caseId]);

  const perform = async (key, path, options, success) => {
    setBusy(key);
    setError("");
    setNotice("");
    try {
      await api(path, options);
      setNotice(success);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  };

  const saveInterview = () => {
    if (!selectedCase || !interview.scheduled_at) return;
    perform(`interview-${selectedCase.id}`, `/hr/cases/${selectedCase.id}/interview`, {
      method: "PUT",
      body: { ...interview, scheduled_at: new Date(interview.scheduled_at).toISOString() },
    }, "Interview schedule saved.");
  };

  const sendInterview = () => {
    if (!selectedCase) return;
    perform(`invite-${selectedCase.id}`, `/hr/cases/${selectedCase.id}/interview/invite`, {
      method: "POST",
    }, "Interview invitation marked as simulated sent. No email was delivered.");
  };

  const requestDocument = (document) => {
    if (!selectedCase) return;
    const recipient = encodeURIComponent(email);
    const query = recipient ? `?recipient=${recipient}` : "";
    perform(`document-${document.id}`, `/hr/cases/${selectedCase.id}/documents/${document.id}/request${query}`, {
      method: "POST",
    }, `${document.label} request marked as simulated sent. No email was delivered.`);
  };

  const saveDocument = (document) => {
    if (!selectedCase) return;
    const edit = documentEdits[document.id] || {};
    perform(`document-${document.id}`, `/hr/cases/${selectedCase.id}/documents/${document.id}`, {
      method: "PATCH",
      body: {
        status: edit.status || document.status,
        required: edit.required ?? document.required,
        rejection_reason: edit.rejection_reason || "",
      },
    }, `${document.label} status updated.`);
  };

  const previewOffer = async () => {
    if (!selectedCase) return;
    setBusy("offer-preview"); setError(""); setNotice("");
    try {
      setOfferDraft(await api(`/hr/cases/${selectedCase.id}/offer/preview`, {
        method: "POST", body: offerTerms,
      }));
    } catch (e) { setError(e.message); }
    finally { setBusy(""); }
  };

  const saveOffer = () => {
    if (!selectedCase || !offerDraft) return;
    perform(`offer-${selectedCase.id}`, `/hr/cases/${selectedCase.id}/offer/draft`, {
      method: "PUT", body: { ...offerTerms, ...offerDraft },
    }, "Offer saved and sent to the hiring manager for approval.");
  };

  const sendOffer = () => {
    if (!selectedCase) return;
    perform(`offer-${selectedCase.id}`, `/hr/cases/${selectedCase.id}/offer/send?recipient=${encodeURIComponent(email)}`, {
      method: "POST",
    }, "Approved offer marked as simulated sent. No email was delivered.");
  };

  const updateOnboarding = (joined = false) => {
    if (!selectedCase) return;
    perform(`onboarding-${selectedCase.id}`, `/hr/cases/${selectedCase.id}/onboarding`, {
      method: "PUT", body: { ...onboarding, joining_date: onboarding.joining_date || null, joined },
    }, joined ? "Candidate marked as Joined." : "Onboarding details saved.");
  };

  const previewJoining = async () => {
    if (!selectedCase) return;
    setBusy("joining-preview"); setError(""); setNotice("");
    try {
      setJoiningDraft(await api(`/hr/cases/${selectedCase.id}/joining-letter/preview`, {
        method: "POST",
      }));
    } catch (e) { setError(e.message); }
    finally { setBusy(""); }
  };

  const saveJoining = () => {
    if (!selectedCase || !joiningDraft) return;
    perform(`joining-${selectedCase.id}`, `/hr/cases/${selectedCase.id}/joining-letter/draft`, {
      method: "PUT", body: joiningDraft,
    }, "Joining letter sent to the hiring manager for approval.");
  };

  const sendJoining = () => {
    if (!selectedCase) return;
    perform(`joining-${selectedCase.id}`, `/hr/cases/${selectedCase.id}/joining-letter/send?recipient=${encodeURIComponent(email)}`, {
      method: "POST",
    }, "Approved joining letter marked as simulated sent. No email was delivered.");
  };

  const updateTemplate = () => {
    perform(`template-${templateKind}`, `/hr/templates/${templateKind}`, {
      method: "PUT", body: templateDraft,
    }, `${templateKind === "offer" ? "Offer" : "Joining"} template saved.`);
  };

  const selectView = (view) => {
    setActiveView(view);
    setSearchParams(view === "governance" ? { view } : {}, { replace: true });
  };

  const openCase = (id) => {
    if (id === caseId) {
      casePanelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    setCaseId(id);
  };

  const reviewApproval = (row, kind, decision) => {
    const path = kind === "offer"
      ? `/hr/cases/${row.id}/offer/approve`
      : `/hr/cases/${row.id}/joining-letter/approve`;
    perform(`${kind}-${row.id}`, path, {
      method: "POST",
      body: { decision, note: approvalNotes[`${kind}-${row.id}`] || "" },
    }, decision === "approve" ? `${kind === "offer" ? "Offer" : "Joining letter"} approved.` : "Changes requested from HR.");
  };

  useEffect(() => {
    setTemplateDraft(templates[templateKind] || EMPTY_TEMPLATES[templateKind]);
  }, [templates, templateKind]);

  if (error && !data && !approvalsOnly) return <div className="panel empty">{error}</div>;
  if (!data && !approvalsOnly) return <div className="panel empty">Loading HR operations…</div>;

  if (approvalsOnly) {
    return (
      <div>
        <header className="page-head">
          <div><h1>HR approvals</h1><p>Approve HR-prepared letters before HR marks them sent. Sending is simulated; no email is delivered.</p></div>
          <button className="btn ghost" onClick={load}>Refresh</button>
        </header>
        {error && <div className="alert error">{error}</div>}
        {notice && <div className="alert success">{notice}</div>}
        {approvalsLoading && <div className="panel empty">Loading letter requests…</div>}
        {!approvalsLoading && !error && !cases.length && <div className="panel empty">No HR letters are waiting for approval.</div>}
        {cases.map((row) => (
          <section className="panel" key={row.id}>
            <h2>{row.candidate_label} · {row.job_title}</h2>
            <p className="muted small">Application status: <StatusBadge value={row.application_status} /></p>
            {row.offer.status === "pending_approval" && (
              <LetterApproval
                kind="offer" row={row} note={approvalNotes[`offer-${row.id}`] || ""}
                onNote={(value) => setApprovalNotes((old) => ({ ...old, [`offer-${row.id}`]: value }))}
                onDecision={(decision) => reviewApproval(row, "offer", decision)}
                busy={busy === `offer-${row.id}`}
              />
            )}
            {row.onboarding.joining_letter_status === "pending_approval" && (
              <LetterApproval
                kind="joining letter" row={row} note={approvalNotes[`joining-${row.id}`] || ""}
                onNote={(value) => setApprovalNotes((old) => ({ ...old, [`joining-${row.id}`]: value }))}
                onDecision={(decision) => reviewApproval(row, "joining", decision)}
                busy={busy === `joining-${row.id}`}
              />
            )}
          </section>
        ))}
      </div>
    );
  }

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>HR Operations</h1>
          <p>Recruiter decisions appear here. Coordinate interviews; for Selected candidates, prepare the offer, record acceptance, then prepare the joining letter.</p>
        </div>
        <button className="btn ghost" onClick={load}>Refresh</button>
      </header>
      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}
      <div className="tabs">
        <button className={`tab ${activeView === "operations" ? "active" : ""}`}
                onClick={() => selectView("operations")}>HR workflow</button>
        <button className={`tab ${activeView === "governance" ? "active" : ""}`}
                onClick={() => selectView("governance")}>Governance &amp; review</button>
      </div>
      {activeView === "governance" ? (
        <HRGovernancePanel data={governanceData} error={governanceError} />
      ) : (
      <>
      <div className="alert info hr-email-note" role="status">
        Demo mode: interview invitations, document requests, offers, and joining letters are recorded as
        simulated sent events only. No emails leave this application. Manager approval is still required
        before offer and joining-letter send actions.
      </div>
      {!!(pendingInterviews.length || pendingProcessing.length) && (
        <div className="alert warn hr-action-summary" role="status">
          <div>
            <strong>HR action required</strong>
            <span className="muted small">
              {" "}{pendingInterviews.length} interview{pendingInterviews.length === 1 ? "" : "s"} needing HR action
              {" · "}{pendingProcessing.length} selected candidate{pendingProcessing.length === 1 ? "" : "s"} to process
            </span>
          </div>
          <div className="row">
            {!!pendingInterviews.length && (
              <a className="btn ghost small" href="#pending-interview-scheduling">Review interview decisions</a>
            )}
            {!!pendingProcessing.length && (
              <a className="btn ghost small" href="#pending-hr-processing">Process selected</a>
            )}
          </div>
        </div>
      )}
      <div className="stat-grid">
        <Metric label="Applied / awaiting screening" value={data.counts.applied_applications} />
        <Metric label="Interview coordination pending" value={data.counts.pending_interviews} />
        <Metric label="Selected / processing" value={data.counts.selected_candidates} />
        <Metric label="Required documents to review" value={data.counts.documents_to_review} />
        <Metric label="Offers to process" value={data.counts.offers_to_process} />
        <Metric label="Onboarding tasks" value={data.counts.onboarding_tasks} />
        <Metric label="Joining in next 30 days" value={data.counts.upcoming_joining} />
      </div>

      <HRQueue
        id="pending-interview-scheduling"
        title="Interview decisions and scheduling"
        rows={interviewCases}
        onOpen={openCase}
        isPending={(row) => !row.interview?.invitation_sent_at}
        progress={(row) => !row.interview?.scheduled_at
          ? "Schedule interview"
          : !row.interview.invitation_sent_at
            ? `Scheduled ${formatIST(row.interview.scheduled_at)} · simulate invitation`
            : `Invitation simulated sent ${formatIST(row.interview.invitation_sent_at)}`}
      />
      <HRQueue
        id="pending-hr-processing"
        title="Selected candidates and offer progress"
        rows={pendingProcessing}
        onOpen={openCase}
        progress={(row) => row.application_status === "selected"
          ? row.offer.status === "pending_approval"
            ? "Offer waiting for manager review"
            : row.offer.status === "approved"
              ? "Offer approved · simulate send"
              : "Prepare offer for review"
          : row.offer.response === "accepted"
            ? "Offer accepted · prepare joining letter"
            : row.offer.response === "declined"
              ? "Offer declined"
              : "Offer sent · waiting for candidate response"}
      />

      <section className="panel">
        <div className="panel-head"><h2>Application tracking</h2><span className="pill">{cases.length} applications</span></div>
        {!cases.length && <div className="empty">Applications appear here when a recruiter uploads a resume for an approved job.</div>}
        {!!cases.length && (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Candidate</th><th>Job</th><th>Application status</th><th>Recruiter decision</th><th>Interview</th><th>Offer</th><th>Joining</th><th></th></tr></thead>
              <tbody>
                {cases.map((row) => (
                  <tr key={row.id}>
                    <td>{row.candidate_label}<div className="muted small">{row.candidate_reference}</div></td>
                    <td>{row.job_title}</td>
                    <td><StatusBadge value={row.application_status} /></td>
                    <td>
                      {row.decision_details
                        ? <><StatusBadge value={row.decision_details.type} /><div className="muted small">
                            {row.decision_details.recorded_by || "Recruiter"} · {formatIST(row.decision_details.recorded_at)}
                          </div></>
                        : "Awaiting recruiter decision"}
                    </td>
                    <td>
                      {row.interview?.scheduled_at ? formatIST(row.interview.scheduled_at) : "Not scheduled"}
                      {row.interview?.invitation_sent_at && <div className="muted small">Invitation simulated</div>}
                    </td>
                    <td>
                      <StatusBadge value={row.offer.status} />
                      {row.offer.sent_at && <div className="muted small">Simulated sent</div>}
                    </td>
                    <td>
                      {row.onboarding.joining_date || "—"}
                      {row.onboarding.joining_sent_at && <div className="muted small">Letter simulated</div>}
                    </td>
                    <td><button className="btn ghost small" onClick={() => openCase(row.id)}>Open</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {selectedCase && (
        <section className="panel hr-case" ref={casePanelRef} tabIndex={-1}>
          <div className="panel-head">
            <div>
              <h2>{selectedCase.candidate_label} · {selectedCase.job_title}</h2>
              <p className="muted small mb-0">
                {selectedCase.candidate_reference} · {selectedCase.screening_id
                  ? `Screening #${selectedCase.screening_id}`
                  : "Awaiting recruiter screening"}
              </p>
            </div>
            <div className="row">
              <StatusBadge value={selectedCase.application_status} />
              <button className="btn ghost small" onClick={() => setCaseId(null)}>Close</button>
            </div>
          </div>
          {selectedCase.decision_details && (
            <div className="alert info">
              <strong>Recruiter decision:</strong>{" "}
              <StatusBadge value={selectedCase.decision_details.type} />
              <span className="muted small">
                {" "}recorded by {selectedCase.decision_details.recorded_by || "recruiter"} on{" "}
                {formatIST(selectedCase.decision_details.recorded_at)}
              </span>
              {selectedCase.decision_details.rationale && (
                <div className="small">Reason: {selectedCase.decision_details.rationale}</div>
              )}
            </div>
          )}
          <label>Candidate email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                   placeholder="candidate@example.com" />
          </label>

          {selectedCase.application_status === "interview" && (
            <div className="hr-section">
              <h3>Interview scheduling</h3>
              <div className="grid-2">
                <label>Date and time
                  <input type="datetime-local" value={interview.scheduled_at}
                         onChange={(e) => setInterview({ ...interview, scheduled_at: e.target.value })} />
                </label>
                <label>Mode
                  <select value={interview.mode} onChange={(e) => setInterview({ ...interview, mode: e.target.value })}>
                    <option value="video">Video</option><option value="phone">Phone</option><option value="in_person">In person</option>
                  </select>
                </label>
                <label>Interviewer
                  <input value={interview.interviewer}
                         onChange={(e) => setInterview({ ...interview, interviewer: e.target.value })}
                         placeholder="Interviewer name" />
                </label>
                <label>Invitation recipient
                  <input type="email" value={interview.recipient}
                         onChange={(e) => setInterview({ ...interview, recipient: e.target.value })} />
                </label>
              </div>
              <div className="row">
                <button className="btn" disabled={busy !== "" || !interview.scheduled_at || !interview.interviewer.trim()}
                        onClick={saveInterview}>Save schedule</button>
                <button className="btn ghost" disabled={busy !== "" || invitationBlockers.length > 0}
                        aria-describedby={invitationBlockers.length ? "interview-invitation-help" : undefined}
                        onClick={sendInterview}>Simulate invitation send</button>
                {selectedCase.interview?.invitation_sent_at && <span className="muted small">Simulated sent {formatIST(selectedCase.interview.invitation_sent_at)}</span>}
              </div>
              {!!invitationBlockers.length && (
                <p className="muted small" id="interview-invitation-help" role="note">
                  {invitationBlockers.join(" ")}
                </p>
              )}
            </div>
          )}

          {["selected", "onboarding"].includes(selectedCase.application_status) && (
            <>
              <div className="hr-section">
                <h3>Document collection and verification</h3>
                <p className="muted small">FairHire tracks statuses only. Ask candidates to use your approved secure channel; do not request sensitive documents as ordinary email attachments.</p>
                <div className="hr-doc-list">
                  {selectedCase.documents.map((document) => {
                    const edit = documentEdits[document.id] || {};
                    return (
                      <div className="hr-doc-row" key={document.id}>
                        <div><strong>{document.label}</strong> <StatusBadge value={edit.status || document.status} />
                          {document.rejection_reason && <div className="muted small">Reason: {document.rejection_reason}</div>}
                          {document.request_sent_at && <div className="muted small">Simulated request sent {formatIST(document.request_sent_at)}</div>}
                        </div>
                        <div className="row">
                          <label className="small">Status
                            <select value={edit.status || document.status}
                                    onChange={(e) => setDocumentEdits((old) => ({ ...old, [document.id]: { ...old[document.id], status: e.target.value } }))}>
                              <option value="pending">Pending</option><option value="submitted">Submitted</option>
                              <option value="verified">Verified</option><option value="rejected">Rejected</option>
                            </select>
                          </label>
                          {(edit.status || document.status) === "rejected" && (
                            <label className="small">Rejection reason
                              <input value={edit.rejection_reason ?? document.rejection_reason}
                                     onChange={(e) => setDocumentEdits((old) => ({ ...old, [document.id]: { ...old[document.id], rejection_reason: e.target.value } }))} />
                            </label>
                          )}
                          <button className="btn ghost small" disabled={busy !== ""}
                                  onClick={() => saveDocument(document)}>Save</button>
                          <button className="btn ghost small" disabled={busy !== ""}
                                  onClick={() => requestDocument(document)}>
                            {document.status === "rejected" ? "Simulate resubmission request" : "Simulate document request"}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {selectedCase.application_status === "selected" && <div className="hr-section">
                <h3>Offer letter</h3>
                <p className="muted small">Offer drafts require Hiring Manager approval. The author cannot approve their own letter.</p>
                <div className="grid-2">
                  <label>Proposed start date<input type="date" value={offerTerms.start_date} onChange={(e) => setOfferTerms({ ...offerTerms, start_date: e.target.value })} /></label>
                  <label>Employment type<input value={offerTerms.employment_type} onChange={(e) => setOfferTerms({ ...offerTerms, employment_type: e.target.value })} /></label>
                  <label>Work location<input value={offerTerms.location} onChange={(e) => setOfferTerms({ ...offerTerms, location: e.target.value })} /></label>
                  <label>Compensation<input value={offerTerms.compensation} onChange={(e) => setOfferTerms({ ...offerTerms, compensation: e.target.value })} /></label>
                </div>
                <div className="row">
                  <StatusBadge value={selectedCase.offer.status} />
                  <button className="btn ghost small" disabled={busy !== "" || !offerTerms.start_date}
                          onClick={previewOffer}>Generate / refresh preview</button>
                  {selectedCase.offer.status === "approved" && (
                    <button className="btn small" disabled={busy !== ""} onClick={sendOffer}>Send approved offer (simulated)</button>
                  )}
                </div>
                {selectedCase.offer.sent_at && <p className="muted small">Offer simulated as sent {formatIST(selectedCase.offer.sent_at)}. No email was delivered.</p>}
                {offerDraft && (
                  <div className="stack" style={{ marginTop: 12 }}>
                    <label>Subject<input value={offerDraft.subject} onChange={(e) => setOfferDraft({ ...offerDraft, subject: e.target.value })} /></label>
                    <label>Offer letter preview<textarea rows={10} value={offerDraft.body} onChange={(e) => setOfferDraft({ ...offerDraft, body: e.target.value })} /></label>
                    <button className="btn" disabled={busy !== ""} onClick={saveOffer}>Save and request manager approval</button>
                  </div>
                )}
              </div>}
            </>
          )}

          {selectedCase.application_status === "onboarding" && (
            <>
              <div className="hr-section">
                <h3>Pre-onboarding</h3>
                <p className="muted small">Record the candidate’s offer response and joining date. Once accepted, HR can prepare the joining letter; background and bank checks remain trackable but do not block this demo flow.</p>
                <div className="grid-2">
                  <label>Candidate offer response
                    <select value={onboarding.offer_response} onChange={(e) => setOnboarding({ ...onboarding, offer_response: e.target.value })}>
                      <option value="pending">Pending</option><option value="accepted">Accepted</option><option value="declined">Declined</option>
                    </select>
                  </label>
                  <label>Background verification
                    <select value={onboarding.background_status} onChange={(e) => setOnboarding({ ...onboarding, background_status: e.target.value })}>
                      <option value="not_started">Not started</option><option value="pending">Pending</option>
                      <option value="clear">Clear</option><option value="review">Needs review</option><option value="failed">Not cleared</option>
                    </select>
                  </label>
                  <label>Joining date<input type="date" value={onboarding.joining_date} onChange={(e) => setOnboarding({ ...onboarding, joining_date: e.target.value })} /></label>
                  <label className="row"><input type="checkbox" checked={onboarding.bank_details_received}
                    onChange={(e) => setOnboarding({ ...onboarding, bank_details_received: e.target.checked })} />Bank details received securely</label>
                </div>
                <div className="row">
                  <button className="btn" disabled={busy !== ""} onClick={() => updateOnboarding()}>Save onboarding</button>
                  <button className="btn ghost" disabled={busy !== "" || !selectedCase.onboarding.joining_date || selectedCase.offer.response !== "accepted"}
                          onClick={previewJoining}>Generate joining letter preview</button>
                  {selectedCase.onboarding.joining_letter_status === "approved" && (
                    <button className="btn" disabled={busy !== ""} onClick={sendJoining}>Send approved joining letter (simulated)</button>
                  )}
                </div>
                {selectedCase.offer.response !== "accepted" && (
                  <p className="muted small">Mark the offer Accepted and save onboarding to enable the joining letter.</p>
                )}
                {selectedCase.onboarding.joining_sent_at && <p className="muted small">Joining letter simulated as sent {formatIST(selectedCase.onboarding.joining_sent_at)}. No email was delivered.</p>}
                {joiningDraft && (
                  <div className="stack" style={{ marginTop: 12 }}>
                    <label>Subject<input value={joiningDraft.subject} onChange={(e) => setJoiningDraft({ ...joiningDraft, subject: e.target.value })} /></label>
                    <label>Joining letter preview<textarea rows={8} value={joiningDraft.body} onChange={(e) => setJoiningDraft({ ...joiningDraft, body: e.target.value })} /></label>
                    <button className="btn" disabled={busy !== ""} onClick={saveJoining}>Save and request manager approval</button>
                  </div>
                )}
                <button className="btn ghost small" disabled={busy !== "" || selectedCase.onboarding.joining_letter_status !== "sent"}
                        onClick={() => updateOnboarding(true)}>Mark candidate Joined</button>
              </div>
            </>
          )}
        </section>
      )}

      <section className="panel">
        <div className="panel-head">
          <h2>Reusable letter templates</h2>
          <select value={templateKind} onChange={(e) => setTemplateKind(e.target.value)}>
            <option value="offer">Offer</option><option value="joining">Joining</option>
          </select>
        </div>
        <p className="muted small">
          Save changes the reusable text used for future candidate previews; it does not send anything.
          Open a candidate to generate a letter, request manager approval, then send it from that profile.
        </p>
        <p className="muted small">Available fields: {(templates[templateKind]?.available_fields || []).map((field) => `{{${field}}}`).join(", ")}</p>
        <div className="stack">
          <label>Subject template<input value={templateDraft.subject_template}
            onChange={(e) => setTemplateDraft({ ...templateDraft, subject_template: e.target.value })} /></label>
          <label>Body template<textarea rows={7} value={templateDraft.body_template}
            onChange={(e) => setTemplateDraft({ ...templateDraft, body_template: e.target.value })} /></label>
          <button className="btn ghost" disabled={busy !== ""} onClick={updateTemplate}>Save reusable template</button>
        </div>
      </section>

      <section className="panel">
        <h2>Upcoming joining dates</h2>
        {!data.upcoming_joining.length && <div className="empty">No joining dates in the next 30 days.</div>}
        {!!data.upcoming_joining.length && (
          <ul className="plain-list">
            {data.upcoming_joining.map((row) => (
              <li key={row.id}>{row.candidate_label} · {row.job_title} · {row.onboarding.joining_date}</li>
            ))}
          </ul>
        )}
      </section>
      </>
      )}
    </div>
  );
}

function LetterApproval({ kind, row, note, onNote, onDecision, busy }) {
  const isOffer = kind === "offer";
  const subject = isOffer ? row.offer.subject : row.onboarding.joining_subject;
  const body = isOffer ? row.offer.body : row.onboarding.joining_body;
  return (
    <div className="hr-approval">
      <h3>{kind === "offer" ? "Offer letter" : "Joining letter"} · {subject}</h3>
      <p className="muted small">Approve or request changes. HR can mark this letter sent after approval; delivery is simulated and no email is sent.</p>
      <pre>{body}</pre>
      <label>Approval note<textarea rows={2} value={note} onChange={(e) => onNote(e.target.value)} /></label>
      <div className="row">
        <button className="btn" disabled={busy} onClick={() => onDecision("approve")}>Approve</button>
        <button className="btn ghost" disabled={busy} onClick={() => onDecision("changes_requested")}>Request changes</button>
      </div>
    </div>
  );
}

function HRQueue({ id, title, rows, onOpen, isPending, progress }) {
  const needsAction = isPending ? rows.some(isPending) : rows.length > 0;
  return (
    <section id={id} className={`panel hr-queue ${needsAction ? "hr-queue-pending" : ""}`}>
      <div className="panel-head">
        <h2>{title}</h2>
        <span className={`pill ${needsAction ? "hr-queue-count" : ""}`}>{rows.length}</span>
      </div>
      {!rows.length && <div className="empty">No candidates in this queue.</div>}
      {!!rows.length && (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Candidate</th><th>Job</th><th>Recruiter decision</th><th>HR progress</th><th></th></tr></thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td>{row.candidate_label}</td>
                  <td>{row.job_title}</td>
                  <td>{row.decision_details
                    ? <StatusBadge value={row.decision_details.type} />
                    : <StatusBadge value={row.application_status} />}</td>
                  <td className="small">{progress?.(row) || <StatusBadge value={row.application_status} />}</td>
                  <td><button className="btn ghost small" onClick={() => onOpen(row.id)}>Open</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function HRGovernancePanel({ data, error }) {
  if (error) return <div className="panel empty">{error}</div>;
  if (!data) return <div className="panel empty">Loading governance review…</div>;

  return (
    <>
      <section className="panel">
        <h2>What this review is for</h2>
        <p className="muted">
          This is an oversight view, not a hiring-decision queue. It helps HR spot screenings that need
          a human check and confirm that recruiters recorded the final decisions.
        </p>
        <ol className="flag-list">
          <li>Open a flagged screening to inspect its evidence and resolve or route the issue.</li>
          <li>Use the decision history to see what the recruiter decided and whether they changed the AI assessment.</li>
          <li>HR can raise concerns, but only recruiters make candidate decisions.</li>
        </ol>
      </section>
      <div className="stat-grid">
        <Metric label="Screenings flagged to inspect" value={data.incidents.length} />
        <Metric label="Resumes with a safety flag" value={data.privacy.injection_flagged_resumes} />
        <Metric label="Recruiter decisions logged" value={data.counts.decisions} />
        <Metric label="Awaiting recruiter decision" value={data.counts.awaiting_review} />
      </div>

      <div className="two-col">
        <section className="panel">
          <div className="panel-head"><h2>Safeguards in the screening workflow</h2><span className="pill">Responsible AI v1</span></div>
          <ul className="flag-list">
            {data.governance_notes.map((note, index) => <li key={index}>{note}</li>)}
          </ul>
        </section>
        <section className="panel">
          <h2>When to escalate</h2>
          <ul className="flag-list">
            <li>Open screenings marked for manual review, failed steps, or resume-safety flags.</li>
            <li>Share the exact resume evidence and approved job criteria with the recruiter when raising a concern.</li>
            <li>Do not change shortlist, interview, rejection, or selection decisions; those belong to recruiters.</li>
            <li>Never request sensitive identity documents as ordinary email attachments.</li>
          </ul>
        </section>
      </div>

      <section className="panel">
        <div className="panel-head">
          <h2>Screenings needing attention</h2>
          <span className="pill">{data.incidents.length}</span>
        </div>
        <p className="muted small">These flags ask for a human check; they do not automatically reject or select a candidate. Open a candidate to inspect the screening details.</p>
        {!data.incidents.length && <div className="empty">No screenings currently need a manual check.</div>}
        {!!data.incidents.length && (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Candidate</th><th>Job</th><th>Status</th><th>What needs checking</th><th>When (IST)</th></tr></thead>
              <tbody>
                {data.incidents.map((incident) => (
                  <tr key={incident.screening_id}>
                    <td><Link to={`/screening/${incident.screening_id}`}>{incident.candidate}</Link></td>
                    <td>{incident.job || "—"}</td>
                    <td><StatusBadge value={incident.status} /></td>
                    <td className="small">
                      {!!incident.errors.length && (
                        <div className="badge red">A screening step did not complete; review the resume evidence.</div>
                      )}
                      {(incident.validation_flags || []).slice(0, 4).map((flag, index) => (
                        <div key={index} className="muted small">{flag.message}</div>
                      ))}
                      {incident.flag_count > 4 && <div className="muted small">+{incident.flag_count - 4} more</div>}
                    </td>
                    <td className="muted small">{formatIST(incident.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <h2>Recent recruiter decisions</h2>
        <p className="muted small">This history records the recruiter’s final choice. “Changed AI assessment” means the recruiter overrode the AI result; “Agreed with AI assessment” means they accepted it. The AI does not make the final decision.</p>
        {!data.recent_decisions.length && <div className="empty">No decisions recorded yet.</div>}
        {!!data.recent_decisions.length && (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Screening</th><th>Recruiter decision</th><th>Relation to AI assessment</th><th>Recorded by</th><th>Reason</th><th>When (IST)</th></tr></thead>
              <tbody>
                {data.recent_decisions.map((decision) => (
                  <tr key={decision.screening_id}>
                    <td><Link to={`/screening/${decision.screening_id}`}>Run #{decision.screening_id}</Link></td>
                    <td><StatusBadge value={decision.final_decision} /></td>
                    <td>{decision.action === "override" ? "Changed AI assessment" : "Agreed with AI assessment"}</td>
                    <td>{decision.recorded_by || "—"}</td>
                    <td className="small">{decision.rationale}</td>
                    <td className="muted small">{formatIST(decision.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
