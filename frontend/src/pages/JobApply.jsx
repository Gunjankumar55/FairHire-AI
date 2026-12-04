import React, { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { BASE } from "../api.js";

/** Public job application page opened from a shared, expiring job link. */
async function publicFetch(path, { method = "GET", body, form } = {}) {
  const headers = {};
  let payload;
  if (form) payload = form;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(`${BASE}${path}`, { method, headers, body: payload });
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = { detail: text }; }
  if (!res.ok) {
    const detail = data?.detail;
    const message = typeof detail === "string"
      ? detail
      : detail?.message || detail?.code || `Request failed (${res.status})`;
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }
  return data;
}

export default function JobApply() {
  const { token } = useParams();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(null);
  const [form, setForm] = useState({ name: "", email: "", phone: "", note: "", consent: false });
  const [file, setFile] = useState(null);

  useEffect(() => {
    publicFetch(`/apply/${token}`)
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [token]);

  const submit = async (event) => {
    event.preventDefault();
    if (!file) { setError("Please attach your resume as a PDF."); return; }
    if (!form.consent) { setError("Please read and accept the consent statement."); return; }
    setBusy(true); setError("");
    const body = new FormData();
    body.append("name", form.name.trim());
    body.append("email", form.email.trim());
    body.append("phone", form.phone.trim());
    body.append("note", form.note.trim());
    body.append("consent", form.consent ? "true" : "false");
    body.append("file", file);
    try {
      const result = await publicFetch(`/apply/${token}`, { method: "POST", form: body });
      setSubmitted(result);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return <div className="portal-shell"><div className="portal-card"><p className="muted">Loading the application form…</p></div></div>;
  }
  if (error && !data) {
    return (
      <div className="portal-shell">
        <div className="portal-card">
          <div className="portal-brand"><img src="/fairhire-logo.png" alt="FairHire AI" /></div>
          <h1>Link unavailable</h1>
          <div className="alert error">{error}</div>
          <p className="muted">Ask the recruiting team for a new application link.</p>
        </div>
      </div>
    );
  }

  if (submitted) {
    return (
      <div className="portal-shell">
        <div className="portal-card">
          <div className="portal-brand"><img src="/fairhire-logo.png" alt="FairHire AI" /></div>
          <span className="badge green">Application submitted</span>
          <h1 style={{ marginTop: 12 }}>Thank you, {submitted.candidate_label}</h1>
          <p>
            Your application for <strong>{submitted.job_title}</strong> has been received by the
            recruiting team. A recruiter will review it and contact you if your profile progresses.
          </p>
          <p className="muted small">
            You may close this page. The recruiting team can see your resume and consent record.
          </p>
        </div>
      </div>
    );
  }

  const { job, consent } = data;

  return (
    <div className="portal-shell">
      <div className="portal-card">
        <div className="portal-brand">
          <img src="/fairhire-logo.png" alt="FairHire AI" />
          <span className="pill">Apply · {data.company_name}</span>
        </div>

        <header className="portal-head">
          <div>
            <p className="muted small mb-0">Job application</p>
            <h1>{job.title}</h1>
          </div>
        </header>

        <p className="muted">{job.description || "No description provided."}</p>
        {!!job.responsibilities && <p className="muted small">{job.responsibilities}</p>}
        <div className="portal-chips">
          {!!job.required_skills && <span className="pill">Required: {job.required_skills}</span>}
          {!!job.preferred_skills && <span className="pill">Preferred: {job.preferred_skills}</span>}
          {!!job.experience_requirements && <span className="pill">Experience: {job.experience_requirements}</span>}
          {!!job.certifications && <span className="pill">Certifications: {job.certifications}</span>}
        </div>

        <section className="portal-section">
          <h2>Your details and resume</h2>
          {error && <div className="alert error">{error}</div>}
          <form className="stack" onSubmit={submit}>
            <label>Full name
              <input required minLength={2} maxLength={200} value={form.name}
                     onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </label>
            <label>Email
              <input type="email" required maxLength={200} value={form.email}
                     onChange={(e) => setForm({ ...form, email: e.target.value })} />
            </label>
            <label>Phone <span className="muted small">(optional)</span>
              <input maxLength={40} value={form.phone}
                     onChange={(e) => setForm({ ...form, phone: e.target.value })} />
            </label>
            <label>Anything you want the recruiting team to know?
              <textarea rows={3} maxLength={2000} value={form.note}
                        onChange={(e) => setForm({ ...form, note: e.target.value })} />
            </label>
            <label>Resume (PDF, max 5 MB)
              <input type="file" accept=".pdf,application/pdf" required
                     onChange={(e) => setFile(e.target.files?.[0] || null)} />
            </label>

            <div className="portal-consent-text">{consent.text}</div>
            <label className="portal-check small">
              <input type="checkbox" checked={form.consent}
                     onChange={(e) => setForm({ ...form, consent: e.target.checked })} />
              I have read and agree to the consent statement above.
            </label>

            <button className="btn" disabled={busy || !form.consent || !file}>
              {busy ? "Submitting…" : "Submit application"}
            </button>
          </form>
        </section>

        <p className="portal-footnote">
          This application link expires on{" "}
          {data.expires_at ? new Date(data.expires_at).toLocaleString() : "an unknown date"}.
        </p>
      </div>
    </div>
  );
}
