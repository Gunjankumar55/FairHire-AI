import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";

const blankCriterion = () => ({ name: "", type: "mandatory", description: "", weight: 1 });

export default function Jobs({ user }) {
  const [jobs, setJobs] = useState([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    title: "",
    description: "",
    responsibilities: "",
    required_skills: "",
    preferred_skills: "",
    experience_requirements: "",
    certifications: "",
    criteria: [
      { name: "Python programming", type: "mandatory", description: "Build backend services in Python.", weight: 1 },
      { name: "REST API development", type: "mandatory", description: "Design and implement HTTP APIs.", weight: 1 },
      { name: "SQL", type: "preferred", description: "Write queries and design schemas.", weight: 0.5 },
    ],
  });

  const load = () => api("/jobs").then(setJobs).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  const setCriterion = (index, key, value) => {
    setForm((f) => ({
      ...f,
      criteria: f.criteria.map((c, i) => (i === index ? { ...c, [key]: value } : c)),
    }));
  };

  const submit = async (e) => {
    e.preventDefault();
    setError(""); setNotice(""); setBusy(true);
    try {
      const payload = { ...form, criteria: form.criteria.map((c) => ({ ...c, weight: Number(c.weight) })) };
      const created = await api("/jobs", { method: "POST", body: payload });
      setNotice(
        created.criteria_warnings?.length
          ? `Job #${created.id} created with ${created.criteria_warnings.length} policy warning(s). A hiring manager must approve it.`
          : `Job #${created.id} created. A hiring manager must approve it before screening.`
      );
      setForm((f) => ({ ...f, title: "", description: "", responsibilities: "", required_skills: "", preferred_skills: "" }));
      load();
    } catch (err) {
      const violations = err.data?.detail?.violations;
      setError(violations ? `${err.message} ${violations.map((v) => v.term || v.message).join(", ")}` : err.message);
    } finally {
      setBusy(false);
    }
  };

  const approve = async (id) => {
    setError("");
    try {
      await api(`/jobs/${id}/approve`, { method: "POST" });
      setNotice(`Job #${id} criteria approved.`);
      load();
    } catch (e) { setError(e.message); }
  };

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Jobs &amp; Criteria</h1>
          <p className="muted">A recruiter creates 3–5 measurable criteria; a hiring manager approves them.</p>
        </div>
      </header>
      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}

      <div className="two-col">
        <section className="panel">
          <h2>Create a job</h2>
          <form onSubmit={submit} className="stack">
            <label>Job title<input required minLength={3} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="Junior Python Backend Developer" /></label>
            <label>Job description<textarea rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></label>
            <label>Responsibilities<textarea rows={2} value={form.responsibilities} onChange={(e) => setForm({ ...form, responsibilities: e.target.value })} /></label>
            <div className="grid-2">
              <label>Required skills<input value={form.required_skills} onChange={(e) => setForm({ ...form, required_skills: e.target.value })} placeholder="Python, SQL, Git" /></label>
              <label>Preferred skills<input value={form.preferred_skills} onChange={(e) => setForm({ ...form, preferred_skills: e.target.value })} placeholder="FastAPI, Docker" /></label>
            </div>
            <div className="grid-2">
              <label>Experience requirements<input value={form.experience_requirements} onChange={(e) => setForm({ ...form, experience_requirements: e.target.value })} placeholder="Optional, job-related only" /></label>
              <label>Certifications<input value={form.certifications} onChange={(e) => setForm({ ...form, certifications: e.target.value })} placeholder="Optional" /></label>
            </div>

            <div className="section-title">Screening criteria <span className="muted small">(3–5)</span></div>
            {form.criteria.map((c, i) => (
              <div className="criterion-editor" key={i}>
                <input required minLength={2} value={c.name} placeholder="Criterion name" onChange={(e) => setCriterion(i, "name", e.target.value)} />
                <select value={c.type} onChange={(e) => setCriterion(i, "type", e.target.value)}>
                  <option value="mandatory">mandatory</option>
                  <option value="preferred">preferred</option>
                </select>
                <input type="number" min="0.1" max="5" step="0.1" value={c.weight} onChange={(e) => setCriterion(i, "weight", e.target.value)} title="Weight" />
                <input value={c.description} placeholder="Measurable description" onChange={(e) => setCriterion(i, "description", e.target.value)} />
                {form.criteria.length > 3 && (
                  <button type="button" className="btn ghost small" onClick={() => setForm((f) => ({ ...f, criteria: f.criteria.filter((_, j) => j !== i) }))}>✕</button>
                )}
              </div>
            ))}
            <div className="row">
              {form.criteria.length < 5 && (
                <button type="button" className="btn ghost" onClick={() => setForm((f) => ({ ...f, criteria: [...f.criteria, blankCriterion()] }))}>+ Add criterion</button>
              )}
              <button className="btn" disabled={busy}>{busy ? "Creating…" : "Create job"}</button>
            </div>
            <p className="muted small">
              Deterministic policy checks reject protected attributes. Wording warnings are advisory;
              the approved criteria are frozen into a version for each screening run.
            </p>
          </form>
        </section>

        <section className="panel">
          <div className="panel-head"><h2>Jobs</h2><button className="btn ghost small" onClick={load}>Refresh</button></div>
          {!jobs.length && <div className="empty">No jobs yet.</div>}
          <div className="job-list">
            {jobs.map((job) => (
              <article className="job-card" key={job.id}>
                <div className="row space-between">
                  <div>
                    <h3>{job.title}</h3>
                    <div className="muted small">Job #{job.id} · criteria v{job.version}</div>
                  </div>
                  <StatusBadge value={job.approval_status} />
                </div>
                <ul className="criteria-list">
                  {job.criteria.map((c) => (
                    <li key={c.id}>
                      <span className={`dot ${c.type}`} />
                      <span>{c.name}</span>
                      <span className="muted small">{c.type} · weight {c.weight}</span>
                    </li>
                  ))}
                </ul>
                {!!job.criteria_warnings?.length && (
                  <div className="alert warn small">
                    {job.criteria_warnings.map((w, i) => <div key={i}>{w.criterion}: {w.message}</div>)}
                  </div>
                )}
                {job.approval_status === "approved" ? (
                  <div className="muted small">Approved by user #{job.approved_by} at {new Date(job.approved_at).toLocaleString()}</div>
                ) : user?.role === "hiring_manager" ? (
                  <button className="btn small" onClick={() => approve(job.id)}>Approve criteria</button>
                ) : (
                  <div className="muted small">Awaiting hiring-manager approval.</div>
                )}
              </article>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
