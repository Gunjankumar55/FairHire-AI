import React, { useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { BASE } from "../api.js";

/**
 * Public candidate-facing page. It is opened from a private magic link and never uses the
 * recruiter/HR session. Only candidate-safe information is rendered: job details, approved
 * requirements, their own resume, consent and their own correction/review requests.
 */
async function portalFetch(path, { method = "GET", body, form } = {}) {
  const headers = {};
  let payload;
  if (form) {
    payload = form;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(`${BASE}${path}`, { method, headers, body: payload });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!res.ok) {
    const detail = data?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : detail?.message || detail?.code || `Request failed (${res.status})`;
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }
  return data;
}

function statusTone(status) {
  if (["granted", "selected", "onboarding"].includes(status)) return "green";
  if (["withdrawn", "rejected"].includes(status)) return "red";
  if (["pending", "on_hold", "interview"].includes(status)) return "amber";
  return "blue";
}

export default function CandidatePortal() {
  const { token } = useParams();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [consentChecked, setConsentChecked] = useState(false);
  const [requestKind, setRequestKind] = useState("correction");
  const [requestMessage, setRequestMessage] = useState("");
  const fileRef = useRef(null);

  const load = async () => {
    try {
      const result = await portalFetch(`/portal/${token}`);
      setData(result);
      setConsentChecked(result.consent?.status === "granted");
      setError("");
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const grantConsent = async (accepted) => {
    setBusy("consent");
    setError("");
    setNotice("");
    try {
      await portalFetch(`/portal/${token}/consent`, {
        method: "POST",
        body: { accepted, policy_version: data.consent?.policy_version },
      });
      setNotice(
        accepted
          ? "Thank you — your consent has been recorded."
          : "Your consent has been withdrawn. You can grant it again at any time."
      );
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  };

  const replaceResume = async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setBusy("resume");
    setError("");
    setNotice("");
    const form = new FormData();
    form.append("file", file);
    try {
      await portalFetch(`/portal/${token}/resume`, { method: "POST", form });
      setNotice("Your corrected resume has been uploaded.");
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const submitRequest = async (event) => {
    event.preventDefault();
    setBusy("request");
    setError("");
    setNotice("");
    try {
      await portalFetch(`/portal/${token}/requests`, {
        method: "POST",
        body: { kind: requestKind, message: requestMessage.trim() },
      });
      setRequestMessage("");
      setNotice("Your request has been sent to the recruiting team.");
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  };

  if (loading) {
    return (
      <div className="portal-shell">
        <div className="portal-card"><p className="muted">Loading your application…</p></div>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="portal-shell">
        <div className="portal-card">
          <div className="portal-brand">
            <img src="/fairhire-logo.png" alt="FairHire AI" />
          </div>
          <h1>Link unavailable</h1>
          <div className="alert error">{error}</div>
          <p className="muted">
            Ask the recruiting team for a new private link. Links can expire or be revoked.
          </p>
        </div>
      </div>
    );
  }

  const { job, criteria } = data;
  const consent = data.consent;

  return (
    <div className="portal-shell">
      <div className="portal-card">
        <div className="portal-brand">
          <img src="/fairhire-logo.png" alt="FairHire AI" />
          <span className="pill">Candidate portal</span>
        </div>

        <header className="portal-head">
          <div>
            <p className="muted small mb-0">Application for</p>
            <h1>{job.title}</h1>
          </div>
          <span className={`badge ${statusTone(data.application_status)}`}>
            {data.application_status_label}
          </span>
        </header>

        <p className="muted">
          Hello {data.candidate_label}. This private page lets you confirm your application details,
          give or withdraw consent, correct your resume before screening, and ask the recruiting
          team for a correction or review.
        </p>

        {error && <div className="alert error">{error}</div>}
        {notice && <div className="alert success">{notice}</div>}

        <section className="portal-section">
          <h2>Job details</h2>
          <p>{job.description || "No description provided."}</p>
          {!!job.responsibilities && <p className="muted">{job.responsibilities}</p>}
          <div className="portal-chips">
            {!!job.required_skills && <span className="pill">Required: {job.required_skills}</span>}
            {!!job.preferred_skills && <span className="pill">Preferred: {job.preferred_skills}</span>}
            {!!job.experience_requirements && <span className="pill">Experience: {job.experience_requirements}</span>}
          </div>
        </section>

        <section className="portal-section">
          <h2>How your application is assessed</h2>
          <p className="muted small">
            These are the approved requirements. A human recruiter makes every final decision based on
            evidence found in your resume. Missing evidence is never treated as a negative claim.
          </p>
          <ol className="criteria-list numbered">
            {criteria.map((criterion) => (
              <li key={criterion.name}>
                <strong>{criterion.name}</strong>{" "}
                <span className={`tag ${criterion.type}`}>{criterion.type}</span>
                <div className="muted small">{criterion.description || "No further description."}</div>
              </li>
            ))}
          </ol>
        </section>

        <section className="portal-section">
          <h2>Your resume</h2>
          <div className="portal-resume">
            <div>
              <strong>{data.resume.filename}</strong>
              <div className="muted small">
                {data.resume.page_count} page{data.resume.page_count === 1 ? "" : "s"} ·{" "}
                {data.resume.source === "candidate_upload" ? "Uploaded by you" : "Provided by the recruiting team"}
              </div>
            </div>
            <a className="btn ghost small" href={`${BASE}/portal/${token}/resume`} target="_blank" rel="noreferrer">
              View PDF
            </a>
          </div>
          {data.resume.can_replace ? (
            <div className="portal-upload">
              <label className="small">
                Correct or replace your resume (PDF, max 5 MB)
                <input ref={fileRef} type="file" accept=".pdf,application/pdf" onChange={replaceResume} disabled={busy === "resume"} />
              </label>
              {busy === "resume" && <p className="muted small">Uploading…</p>}
            </div>
          ) : (
            <p className="muted small">
              Screening has started, so the resume can no longer be replaced here. Use the request form
              below to ask for a correction or review.
            </p>
          )}
        </section>

        <section className="portal-section">
          <h2>Consent</h2>
          <div className="portal-consent-text">{consent.text}</div>
          <div className="portal-consent-row">
            <span className={`badge ${statusTone(consent.status)}`}>
              {consent.status === "granted"
                ? "Consent granted"
                : consent.status === "withdrawn"
                  ? "Consent withdrawn"
                  : "Consent pending"}
            </span>
            <span className="muted small">Policy {consent.policy_version}</span>
          </div>
          {consent.status !== "granted" && (
            <label className="portal-check small">
              <input
                type="checkbox"
                checked={consentChecked}
                onChange={(e) => setConsentChecked(e.target.checked)}
              />
              I have read and agree to the consent statement above.
            </label>
          )}
          <div className="row" style={{ marginTop: 12 }}>
            {consent.status !== "granted" ? (
              <button
                className="btn"
                disabled={!consentChecked || busy === "consent"}
                onClick={() => grantConsent(true)}
              >
                {busy === "consent" ? "Saving…" : "Grant consent"}
              </button>
            ) : (
              <button
                className="btn ghost"
                disabled={busy === "consent"}
                onClick={() => grantConsent(false)}
              >
                Withdraw consent
              </button>
            )}
          </div>
        </section>

        <section className="portal-section">
          <h2>Request a correction or review</h2>
          <p className="muted small">
            Use this if something in your application is wrong or you want a human to review it.
          </p>
          <form className="stack" onSubmit={submitRequest}>
            <label>Type
              <select value={requestKind} onChange={(e) => setRequestKind(e.target.value)}>
                <option value="correction">Correct my details</option>
                <option value="review">Request a human review</option>
              </select>
            </label>
            <label>Message
              <textarea
                rows={4}
                required
                minLength={5}
                maxLength={2000}
                value={requestMessage}
                onChange={(e) => setRequestMessage(e.target.value)}
                placeholder="Tell the recruiting team what needs attention."
              />
            </label>
            <button className="btn" disabled={busy === "request" || requestMessage.trim().length < 5}>
              {busy === "request" ? "Sending…" : "Send request"}
            </button>
          </form>

          {!!data.requests?.length && (
            <div className="portal-requests">
              <h3>Your requests</h3>
              {data.requests.map((request) => (
                <div className="portal-request" key={request.id}>
                  <div className="row space-between">
                    <strong>{request.kind === "correction" ? "Correction" : "Review"}</strong>
                    <span className={`badge ${request.status === "resolved" ? "green" : "amber"}`}>
                      {request.status}
                    </span>
                  </div>
                  <p className="small mb-0">{request.message}</p>
                  {request.resolution_note && (
                    <p className="muted small mb-0">Recruiting team: {request.resolution_note}</p>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        <p className="portal-footnote">
          {data.demo_note} This link expires on{" "}
          {data.expires_at ? new Date(data.expires_at).toLocaleString() : "an unknown date"}.
        </p>
      </div>
    </div>
  );
}
