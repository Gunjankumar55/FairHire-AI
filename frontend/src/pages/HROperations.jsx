import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, fetchBlob } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";
import { formatIST } from "../utils/formatDate.js";

function deliveryLabel(message) {
  return message.delivery_mode === "simulated"
    ? "Simulated · no e-mail sent"
    : `Sent via ${message.delivery_mode}`;
}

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
  const [portalRequests, setPortalRequests] = useState([]);
  const [portalLinks, setPortalLinks] = useState({});
  const [portalBusy, setPortalBusy] = useState("");
  const [caseId, setCaseId] = useState(null);
  const casePanelRef = useRef(null);
  const [email, setEmail] = useState("");
  const [interview, setInterview] = useState({
    scheduled_at: "", mode: "video", interviewer: "", recipient: "",
  });
  const [interviewEmailDraft, setInterviewEmailDraft] = useState(null);
  const [offerTerms, setOfferTerms] = useState({
    start_date: "", employment_type: "Full-time", location: "", compensation: "",
    department: "", reporting_manager: "", acceptance_deadline: "",
    company_email: "", company_website: "",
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
  const [outboxMessage, setOutboxMessage] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");

  const selectedCase = useMemo(
    () => caseId == null ? null : cases.find((row) => row.id === caseId) || null,
    [cases, caseId]
  );
  const deliveryMode = data?.delivery_mode || "simulated";
  const liveEmail = deliveryMode === "smtp";
  const mailMisconfigured = deliveryMode === "smtp_misconfigured";
  const providerLabel = "Gmail SMTP";
  const confirmDelivery = (label, recipient = email) => !mailMisconfigured && window.confirm(
    liveEmail
      ? `Send ${label} email to ${recipient} using ${providerLabel}?`
      : `Mark ${label} as simulated sent? No email will be delivered.`
  );
  const deliverySuccess = (label) => liveEmail
    ? `${label} email sent through ${providerLabel}.`
    : `${label} marked as simulated sent. No email was delivered.`;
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
  const canSendInvitation = Boolean(
    interview.scheduled_at
    && interview.interviewer.trim()
    && (interview.recipient.trim() || email.trim())
  );
  const outstandingDocumentCount = selectedCase?.documents.filter(
    (document) => ["pending", "rejected"].includes(document.status)
  ).length || 0;

  const load = async () => {
    setError("");
    if (approvalsOnly) setApprovalsLoading(true);
    try {
      if (approvalsOnly) {
        setCases(await api("/hr/approvals"));
      } else {
        const dashboard = await api("/hr/dashboard");
        setData(dashboard);
        setCases(dashboard.cases);
        api("/compliance/dashboard")
          .then((governance) => {
            setGovernanceData(governance);
            setGovernanceError("");
          })
          .catch((e) => setGovernanceError(e.message));
        api("/hr/candidate-requests?status=open")
          .then(setPortalRequests)
          .catch(() => setPortalRequests([]));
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
    setInterviewEmailDraft(null);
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
      department: selectedCase.offer?.details?.department || "",
      reporting_manager: selectedCase.offer?.details?.reporting_manager || "",
      acceptance_deadline: selectedCase.offer?.details?.acceptance_deadline || "",
      company_email: selectedCase.offer?.details?.company_email || "",
      company_website: selectedCase.offer?.details?.company_website || "",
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
      const result = await api(path, options);
      setNotice(success);
      await load();
      return result;
    } catch (e) {
      setError(e.message);
      return null;
    } finally {
      setBusy("");
    }
  };

  // Keep the form in sync with what the server stored (for example the recipient it resolved
  // from the resume when the field was left blank). Without this the "saved" check never
  // matches and the invitation button stays disabled.
  const applyInterview = (saved) => {
    if (!saved) return;
    setInterview({
      scheduled_at: localDateTime(saved.scheduled_at),
      mode: saved.mode || "video",
      interviewer: saved.interviewer || "",
      recipient: saved.recipient || "",
    });
    if (saved.recipient) setEmail(saved.recipient);
  };

  const updateInterview = (changes) => {
    setInterview((current) => ({ ...current, ...changes }));
    setInterviewEmailDraft(null);
  };

  const previewInterview = async () => {
    if (!selectedCase || !interview.scheduled_at || !interview.interviewer.trim()) return;
    setBusy("interview-preview"); setError(""); setNotice("");
    try {
      const draft = await api(`/hr/cases/${selectedCase.id}/interview/preview`, {
        method: "POST",
        body: {
          ...interview,
          recipient: interview.recipient.trim() || email.trim(),
          scheduled_at: new Date(interview.scheduled_at).toISOString(),
        },
      });
      setInterviewEmailDraft(draft);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  };

  const persistInterview = async () => {
    const recipient = interview.recipient.trim() || email.trim();
    const savedCase = await api(`/hr/cases/${selectedCase.id}/interview`, {
      method: "PUT",
      body: { ...interview, recipient, scheduled_at: new Date(interview.scheduled_at).toISOString() },
    });
    applyInterview(savedCase?.interview);
    return savedCase;
  };

  const saveInterview = async () => {
    if (!selectedCase || !interview.scheduled_at) return;
    setBusy(`interview-${selectedCase.id}`);
    setError("");
    setNotice("");
    try {
      await persistInterview();
      setNotice("Interview schedule saved. You can now send the invitation.");
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  };

  const sendInterview = async () => {
    if (!selectedCase || !interview.scheduled_at || !interview.interviewer.trim() || !interviewEmailDraft) return;
    const recipient = interview.recipient.trim() || email.trim();
    if (!confirmDelivery("interview invitation", recipient)) return;
    setBusy(`invite-${selectedCase.id}`);
    setError("");
    setNotice("");
    try {
      // Saving first makes the demo forgiving: the current form values are always the ones
      // recorded, even if the user forgot to press "Save schedule".
      if (!interviewScheduleSaved) await persistInterview();
      const result = await api(`/hr/cases/${selectedCase.id}/interview/invite`, {
        method: "POST",
        body: {
          subject: interviewEmailDraft.subject,
          body: interviewEmailDraft.body,
        },
      });
      if (result?.case?.interview) applyInterview(result.case.interview);
      if (result?.outbox_message) setOutboxMessage(result.outbox_message);
      setNotice(deliverySuccess("Interview invitation"));
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  };

  const requestAllDocuments = async () => {
    if (!selectedCase) return;
    const outstanding = selectedCase.documents.filter(
      (document) => ["pending", "rejected"].includes(document.status)
    );
    if (!outstanding.length || !confirmDelivery(
      `requests for ${outstanding.length} outstanding document${outstanding.length === 1 ? "" : "s"}`
    )) return;
    const recipient = encodeURIComponent(email);
    const query = recipient ? `?recipient=${recipient}` : "";
    const result = await perform(`documents-${selectedCase.id}`, `/hr/cases/${selectedCase.id}/documents/request${query}`, {
      method: "POST",
    }, deliverySuccess("Document request"));
    if (result?.outbox_message) setOutboxMessage(result.outbox_message);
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

  const sendOffer = async () => {
    if (!selectedCase) return;
    if (!confirmDelivery("approved offer")) return;
    const result = await perform(
      `offer-${selectedCase.id}`,
      `/hr/cases/${selectedCase.id}/offer/send?recipient=${encodeURIComponent(email)}`,
      { method: "POST" },
      deliverySuccess("Approved offer")
    );
    if (result?.outbox_message) setOutboxMessage(result.outbox_message);
  };

  const openOutbox = async (messageId) => {
    if (!messageId) return;
    setBusy("outbox"); setError("");
    try {
      setOutboxMessage(await api(`/hr/outbox/${messageId}`));
    } catch (e) { setError(e.message); }
    finally { setBusy(""); }
  };

  const downloadOutbox = async (messageId) => {
    try {
      const blob = await fetchBlob(`/hr/outbox/${messageId}/download`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `fairhire-offer-${messageId}.txt`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setError(e.message); }
  };

  const openOutboxAttachment = async (messageId, download = false) => {
    try {
      const blob = await fetchBlob(
        `/hr/outbox/${messageId}/attachment${download ? "?download=true" : ""}`,
      );
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = outboxMessage?.attachment?.filename || `fairhire-offer-${messageId}.pdf`;
      if (!download) {
        a.target = "_blank";
        a.rel = "noopener";
      }
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (e) { setError(e.message); }
  };

  const resolveNotification = (task) => {
    const note = window.prompt("Mark this HR task as handled. Add a short note (optional):", "") || "";
    perform(`task-${task.id}`, `/hr/notifications/${task.id}/resolve`, {
      method: "POST", body: { note },
    }, "HR task marked as handled.");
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

  const sendJoining = async () => {
    if (!selectedCase) return;
    if (!confirmDelivery("approved joining letter")) return;
    const result = await perform(
      `joining-${selectedCase.id}`,
      `/hr/cases/${selectedCase.id}/joining-letter/send?recipient=${encodeURIComponent(email)}`,
      { method: "POST" },
      deliverySuccess("Approved joining letter")
    );
    if (result?.outbox_message) setOutboxMessage(result.outbox_message);
  };

  const createPortalLink = async (row) => {
    setPortalBusy(`link-${row.id}`);
    setError(""); setNotice("");
    try {
      const result = await api(`/hr/cases/${row.id}/invite`, { method: "POST" });
      setPortalLinks((current) => ({ ...current, [row.id]: result.url }));
      setNotice(`Private candidate link created for ${row.candidate_label}. It expires ${formatIST(result.expires_at)}.`);
    } catch (e) {
      setError(e.message);
    } finally {
      setPortalBusy("");
    }
  };

  const resolvePortalRequest = async (row) => {
    const note = window.prompt("Resolution note for the candidate (optional):", "") ?? null;
    if (note === null) return;
    setPortalBusy(`request-${row.id}`);
    setError(""); setNotice("");
    try {
      await api(`/hr/candidate-requests/${row.id}/resolve`, { method: "POST", body: { note } });
      setPortalRequests((current) => current.filter((item) => item.id !== row.id));
      setNotice("Candidate request marked resolved.");
    } catch (e) {
      setError(e.message);
    } finally {
      setPortalBusy("");
    }
  };

  const copyPortalLink = async (url) => {
    try {
      await navigator.clipboard.writeText(url);
      setNotice("Candidate link copied to the clipboard.");
    } catch {
      setNotice("Copy failed — select the link and copy it manually.");
    }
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

  if (error && !data && !approvalsOnly) return <div className="panel empty">{error}</div>;
  if (!data && !approvalsOnly) return <div className="panel empty">Loading HR operations…</div>;

  if (approvalsOnly) {
    return (
      <div>
        <header className="page-head">
          <div><h1>HR approvals</h1><p>Approve HR-prepared letters before HR handles delivery according to workspace configuration.</p></div>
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
        <button className={`tab ${activeView === "portal" ? "active" : ""}`}
                onClick={() => selectView("portal")}>
          Candidate portal{portalRequests.length ? ` · ${portalRequests.length}` : ""}
        </button>
      </div>
      {activeView === "governance" ? (
        <HRGovernancePanel data={governanceData} error={governanceError} />
      ) : activeView === "portal" ? (
        <>
          <section className="panel">
            <div className="panel-head">
              <div>
                <h2>Candidate correction &amp; review requests</h2>
                <p className="muted small mb-0">
                  Requests submitted through a candidate's private link. Resolve them after updating the
                  candidate record or answering the candidate.
                </p>
              </div>
              <span className="pill">{portalRequests.length} open</span>
            </div>
            {!portalRequests.length ? (
              <div className="empty">No open candidate requests.</div>
            ) : (
              <div className="portal-requests">
                {portalRequests.map((row) => (
                  <div className="portal-request" key={row.id}>
                    <div className="row space-between">
                      <div>
                        <strong>{row.candidate_label}</strong>
                        <span className="muted small"> · {row.job_title}</span>
                      </div>
                      <span className="badge amber">{row.kind}</span>
                    </div>
                    <p className="small mb-0">{row.message}</p>
                    <div className="row space-between" style={{ marginTop: 8 }}>
                      <span className="muted small">{formatIST(row.created_at)}</span>
                      <button className="btn small" disabled={portalBusy === `request-${row.id}`}
                              onClick={() => resolvePortalRequest(row)}>
                        {portalBusy === `request-${row.id}` ? "Resolving…" : "Mark resolved"}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
          <section className="panel">
            <div className="panel-head">
              <div>
                <h2>Send a private candidate link</h2>
                <p className="muted small mb-0">
                  The candidate opens the link in a browser without a FairHire login. Creating a new
                  link revokes the previous one for that application.
                </p>
              </div>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Candidate</th><th>Job</th><th>Status</th><th>Private link</th></tr>
                </thead>
                <tbody>
                  {cases.map((row) => (
                    <tr key={row.id}>
                      <td>{row.candidate_label}</td>
                      <td>{row.job_title}</td>
                      <td><StatusBadge value={row.application_status} /></td>
                      <td>
                        <div className="row" style={{ flexWrap: "wrap" }}>
                          {portalLinks[row.id] ? (
                            <>
                              <input readOnly className="portal-link-input"
                                     value={portalLinks[row.id]}
                                     onFocus={(e) => e.target.select()} />
                              <button className="btn ghost tiny" onClick={() => copyPortalLink(portalLinks[row.id])}>Copy</button>
                              <a className="btn ghost tiny" href={portalLinks[row.id]} target="_blank" rel="noreferrer">Open</a>
                            </>
                          ) : (
                            <button className="btn ghost tiny" disabled={portalBusy === `link-${row.id}`}
                                    onClick={() => createPortalLink(row)}>
                              {portalBusy === `link-${row.id}` ? "Creating…" : "Create link"}
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      ) : (
      <>
      {mailMisconfigured && (
        <div className="alert error" role="alert">
          Outgoing email is unavailable because SMTP is not configured.
        </div>
      )}
      <p className="muted small hr-inbox-note">
        Incoming candidate replies are not synced into FairHire. Check the Gmail inbox;
        confirmed outgoing messages can be reviewed in Mail delivery history.
      </p>
      {!!(data.notifications || []).length && (
        <section className="panel hr-notifications">
          <div className="panel-head">
            <div>
              <h2>Handed over by recruiters</h2>
              <p className="muted small mb-0">
                Immediate HR tasks. High-priority requests are highlighted in red; routine hand-offs in green.
              </p>
            </div>
            <span className="pill">{data.notifications.length} open</span>
          </div>
          <ul className="notification-list">
            {data.notifications.map((task) => (
              <li key={task.id} className={`notification ${task.priority === "high" ? "high" : "normal"}`}>
                <div>
                  <div className="row">
                    <strong>{task.candidate_label}</strong>
                    <span className="muted small">{task.candidate_reference} · {task.job_title}</span>
                    <span className={`badge ${task.priority === "high" ? "red" : "green"}`}>
                      {task.priority === "high" ? "Priority" : "Routine"}
                    </span>
                  </div>
                  <div className="small">{task.message || `Recruiter requested: ${task.kind.replaceAll("_", " ")}`}</div>
                  <div className="muted small">From {task.requested_by} · {formatIST(task.created_at)}</div>
                </div>
                <div className="row">
                  {task.screening_id && <Link className="btn ghost small" to={`/screening/${task.screening_id}?tab=report`}>Open candidate</Link>}
                  <button className="btn small" disabled={busy !== ""} onClick={() => resolveNotification(task)}>
                    Mark handled
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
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
            ? `Scheduled ${formatIST(row.interview.scheduled_at)} · ${liveEmail ? "send invitation" : "simulate invitation"}`
            : `${row.interview.delivery_mode !== "simulated" ? "Invitation email sent" : "Invitation simulated sent"} ${formatIST(row.interview.invitation_sent_at)}`}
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
            ? `Offer approved · ${liveEmail ? "send" : "simulate send"}`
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
                      {row.interview?.invitation_sent_at && <div className="muted small">{row.interview.delivery_mode !== "simulated" ? "Invitation email sent" : "Invitation simulated"}</div>}
                    </td>
                    <td>
                      <StatusBadge value={row.offer.status} />
                      {row.offer.sent_at && <div className="muted small">{row.offer.delivery_mode !== "simulated" ? "Email sent" : "Simulated sent"}</div>}
                    </td>
                    <td>
                      {row.onboarding.joining_date || "—"}
                      {row.onboarding.joining_sent_at && <div className="muted small">{row.onboarding.joining_delivery_mode !== "simulated" ? "Letter email sent" : "Letter simulated"}</div>}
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
                         onChange={(e) => updateInterview({ scheduled_at: e.target.value })} />
                </label>
                <label>Mode
                  <select value={interview.mode} onChange={(e) => updateInterview({ mode: e.target.value })}>
                    <option value="video">Video</option><option value="phone">Phone</option><option value="in_person">In person</option>
                  </select>
                </label>
                <label>Interviewer
                  <input value={interview.interviewer}
                         onChange={(e) => updateInterview({ interviewer: e.target.value })}
                         placeholder="Interviewer name" />
                </label>
                <label>Invitation recipient
                  <input type="email" value={interview.recipient}
                         onChange={(e) => updateInterview({ recipient: e.target.value })} />
                </label>
              </div>
              <div className="row">
                <button className="btn" disabled={busy !== "" || !canSendInvitation}
                        onClick={saveInterview}>Save schedule</button>
                <button className="btn ghost" disabled={busy !== "" || !canSendInvitation}
                        onClick={previewInterview}>Preview / edit invitation</button>
                <button className="btn ghost" disabled={busy !== "" || !canSendInvitation || !interviewEmailDraft || mailMisconfigured}
                        aria-describedby={!interviewScheduleSaved ? "interview-invitation-help" : undefined}
                        onClick={sendInterview}>{liveEmail ? "Send invitation" : "Simulate invitation send"}</button>
                {selectedCase.interview?.invitation_sent_at && <span className="muted small">{selectedCase.interview.delivery_mode !== "simulated" ? "Email sent" : "Simulated sent"} {formatIST(selectedCase.interview.invitation_sent_at)}</span>}
              </div>
              {interviewEmailDraft && (
                <div className="stack interview-email-editor">
                  <strong>
                    Interview invitation · scheduled details included
                  </strong>
                  <label>Subject
                    <input value={interviewEmailDraft.subject} onChange={(e) => setInterviewEmailDraft({
                      ...interviewEmailDraft, subject: e.target.value,
                    })} />
                  </label>
                  <label>Message
                    <textarea rows={7} value={interviewEmailDraft.body} onChange={(e) => setInterviewEmailDraft({
                      ...interviewEmailDraft, body: e.target.value,
                    })} />
                  </label>
                  <p className="muted small mb-0">To: {interviewEmailDraft.recipient}. Review and edit the subject or message before sending.</p>
                </div>
              )}
              {!interviewScheduleSaved && canSendInvitation && !selectedCase.interview?.invitation_sent_at && (
                <p className="muted small" id="interview-invitation-help" role="note">
                  The current schedule will be saved automatically before the invitation is recorded.
                </p>
              )}
            </div>
          )}

          {["selected", "onboarding"].includes(selectedCase.application_status) && (
            <>
              <div className="hr-section">
                <h3>Document collection and verification</h3>
                <p className="muted small">FairHire tracks statuses only. Ask candidates to use your approved secure channel; do not request sensitive documents as ordinary email attachments.</p>
                <div className="row">
                  <button
                    className="btn"
                    disabled={busy !== "" || mailMisconfigured || outstandingDocumentCount === 0}
                    onClick={requestAllDocuments}
                  >
                    {liveEmail ? "Send" : "Simulate"} request for all outstanding documents
                    {outstandingDocumentCount ? ` (${outstandingDocumentCount})` : ""}
                  </button>
                </div>
                <div className="hr-doc-list">
                  {selectedCase.documents.map((document) => {
                    const edit = documentEdits[document.id] || {};
                    return (
                      <div className="hr-doc-row" key={document.id}>
                        <div><strong>{document.label}</strong> <StatusBadge value={edit.status || document.status} />
                          {document.rejection_reason && <div className="muted small">Reason: {document.rejection_reason}</div>}
                          {document.request_sent_at && <div className="muted small">{document.delivery_mode !== "simulated" ? "Email request sent" : "Simulated request sent"} {formatIST(document.request_sent_at)}</div>}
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
                          <button className="btn ghost small" disabled={busy !== "" || mailMisconfigured}
                                  onClick={() => saveDocument(document)}>Save</button>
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
                  <label>Department (optional)<input value={offerTerms.department} onChange={(e) => setOfferTerms({ ...offerTerms, department: e.target.value })} /></label>
                  <label>Reporting manager (optional)<input value={offerTerms.reporting_manager} onChange={(e) => setOfferTerms({ ...offerTerms, reporting_manager: e.target.value })} /></label>
                  <label>Acceptance deadline (optional)<input type="date" value={offerTerms.acceptance_deadline} onChange={(e) => setOfferTerms({ ...offerTerms, acceptance_deadline: e.target.value })} /></label>
                  <label>Company email (optional)<input type="email" value={offerTerms.company_email} onChange={(e) => setOfferTerms({ ...offerTerms, company_email: e.target.value })} /></label>
                  <label>Company website (optional)<input type="url" value={offerTerms.company_website} onChange={(e) => setOfferTerms({ ...offerTerms, company_website: e.target.value })} placeholder="https://example.com" /></label>
                </div>
                <p className="muted small">Review and edit the generated letter below before requesting approval. Optional details left blank are omitted.</p>
                <div className="row">
                  <StatusBadge value={selectedCase.offer.status} />
                  <button className="btn ghost small" disabled={busy !== "" || !offerTerms.start_date}
                          onClick={previewOffer}>Generate / refresh preview</button>
                  {selectedCase.offer.status === "approved" && (
                    <button className="btn small" disabled={busy !== "" || mailMisconfigured} onClick={sendOffer}>{liveEmail ? "Send approved offer" : "Send approved offer (simulated)"}</button>
                  )}
                  {selectedCase.offer.outbox_id && (
                    <button className="btn ghost small" disabled={busy !== ""} onClick={() => openOutbox(selectedCase.offer.outbox_id)}>
                      Preview sent offer
                    </button>
                  )}
                </div>
                {selectedCase.offer.sent_at && <p className="muted small">{selectedCase.offer.delivery_mode !== "simulated" ? "Offer email sent" : "Offer simulated as sent; no email was delivered"} {formatIST(selectedCase.offer.sent_at)}.</p>}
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
                    <button className="btn" disabled={busy !== "" || mailMisconfigured} onClick={sendJoining}>{liveEmail ? "Send approved joining letter" : "Send approved joining letter (simulated)"}</button>
                  )}
                </div>
                {selectedCase.offer.response !== "accepted" && (
                  <p className="muted small">Mark the offer Accepted and save onboarding to enable the joining letter.</p>
                )}
                {selectedCase.onboarding.joining_sent_at && <p className="muted small">{selectedCase.onboarding.joining_delivery_mode !== "simulated" ? "Joining letter email sent" : "Joining letter simulated as sent; no email was delivered"} {formatIST(selectedCase.onboarding.joining_sent_at)}.</p>}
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

      {outboxMessage && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Outbox message preview">
          <div className="modal outbox-modal">
            <div className="modal-head">
              <div>
                <div className="eyebrow">Outbox message #{outboxMessage.id} · {outboxMessage.status}</div>
                <h2>{outboxMessage.subject}</h2>
                <p className="muted small mb-0">
                  To {outboxMessage.recipient} · {formatIST(outboxMessage.created_at)} ·{" "}
                  <span className={`badge ${outboxMessage.delivery_mode === "simulated" ? "amber" : "green"}`}>
                    {deliveryLabel(outboxMessage)}
                  </span>
                </p>
              </div>
              <button className="btn ghost small" onClick={() => setOutboxMessage(null)}>✕</button>
            </div>
            <div className="email-preview">
              <div className="email-preview-head">
                <span><strong>From:</strong> FairHire HR</span>
                <span><strong>To:</strong> {outboxMessage.recipient}</span>
              </div>
              <pre>{outboxMessage.body}</pre>
            </div>
            {outboxMessage.attachment && (
              <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                <span className="badge blue">PDF attached</span>
                <span className="muted small">
                  {outboxMessage.attachment.filename}
                  {outboxMessage.attachment.size_bytes
                    ? ` · ${Math.max(1, Math.round(outboxMessage.attachment.size_bytes / 1024))} KB`
                    : ""}
                </span>
                <button className="btn ghost small" onClick={() => openOutboxAttachment(outboxMessage.id)}>
                  Preview PDF
                </button>
                <button className="btn ghost small" onClick={() => openOutboxAttachment(outboxMessage.id, true)}>
                  Download PDF
                </button>
              </div>
            )}
            <div className="row">
              <button className="btn" onClick={() => downloadOutbox(outboxMessage.id)}>Download message (.txt)</button>
              <button className="btn ghost" onClick={() => setOutboxMessage(null)}>Close</button>
            </div>
            <p className="muted small mb-0">
              {outboxMessage.delivery_mode === "simulated"
                ? "This message is stored in the local SQLite outbox. Simulated delivery means no external e-mail left the application."
                : `This message was delivered through ${outboxMessage.delivery_mode}. A copy is retained in the outbox for audit.`}
            </p>
          </div>
        </div>
      )}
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
    <div className={`hr-approval urgency-${row.approval_urgency?.tone || "green"}`}>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <h3>{kind === "offer" ? "Offer letter" : "Joining letter"} · {subject}</h3>
        <span className={`badge ${row.approval_urgency?.tone || "green"}`}>
          {row.approval_urgency?.label || "New"}
        </span>
      </div>
      <p className="muted small">Approve or request changes. HR handles delivery after approval according to workspace configuration.</p>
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
