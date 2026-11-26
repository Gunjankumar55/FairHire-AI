import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";
import { canApproveCriteria, canRecruit } from "../utils/access.js";

const blankCriterion = () => ({ name: "", type: "mandatory", description: "", weight: 1 });

export default function Jobs({ user }) {
  const [jobs, setJobs] = useState([]);
  const [screenings, setScreenings] = useState([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [editForm, setEditForm] = useState(null);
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

  const load = () =>
    Promise.all([api("/jobs"), api("/screenings")])
      .then(([jobRows, runRows]) => { setJobs(jobRows); setScreenings(runRows); })
      .catch((e) => setError(e.message));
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
          : `Job #${created.id} created. A hiring manager must approve the criteria before screening.`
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
    setError(""); setNotice("");
    try {
      await api(`/jobs/${id}/approve`, { method: "POST" });
      setNotice(`Criteria for job #${id} approved. Screening can now start.`);
      load();
    } catch (e) { setError(e.message); }
  };

  const remove = async (job) => {
    const count = screenings.filter((s) => s.job_id === job.id).length;
    const warning = count
      ? `Delete "${job.title}"?\n\nThis also deletes ${count} screening run(s), their evidence and decisions. Resumes stay in the candidate library. This cannot be undone.`
      : `Delete "${job.title}"? This cannot be undone.`;
    if (!window.confirm(warning)) return;
    setError(""); setNotice("");
    try {
      await api(`/jobs/${job.id}`, { method: "DELETE" });
      setNotice(`Job "${job.title}" deleted.`);
      load();
    } catch (e) { setError(e.message); }
  };

  const startEdit = (job) => {
    setError(""); setNotice("");
    setEditingId(job.id);
    setEditForm({
      title: job.title || "",
      description: job.description || "",
      responsibilities: job.responsibilities || "",
      required_skills: job.required_skills || "",
      preferred_skills: job.preferred_skills || "",
      experience_requirements: job.experience_requirements || "",
      certifications: job.certifications || "",
      criteria: (job.criteria || []).map((c) => ({
        name: c.name || "", type: c.type || "mandatory", description: c.description || "", weight: c.weight ?? 1,
      })),
    });
  };

  const setEditCriterion = (index, key, value) => {
    setEditForm((f) => ({
      ...f,
      criteria: f.criteria.map((c, i) => (i === index ? { ...c, [key]: value } : c)),
    }));
  };

  const saveEdit = async (jobId) => {
    setError(""); setNotice(""); setBusy(true);
    try {
      const payload = { ...editForm, criteria: editForm.criteria.map((c) => ({ ...c, weight: Number(c.weight) })) };
      const updated = await api(`/jobs/${jobId}`, { method: "PUT", body: payload });
      setNotice(updated.approval_status === "pending"
        ? `Job updated. Criteria changed, so hiring manager approval is required again (v${updated.version}).`
        : `Job details updated.`);
      setEditingId(null); setEditForm(null);
      load();
    } catch (err) {
      const violations = err.data?.detail?.violations;
      setError(violations ? `${err.message} ${violations.map((v) => v.term || v.message).join(", ")}` : err.message);
    } finally { setBusy(false); }
  };

  const runsFor = (jobId) => screenings.filter((s) => s.job_id === jobId);

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Jobs &amp; criteria</h1>
          <p>
            A recruiter writes 3–5 measurable criteria; a hiring manager approves them. Approved
            criteria are frozen into a version for every screening run.
          </p>
        </div>
        {canRecruit(user) && <Link className="btn ghost" to="/candidates">Upload resumes</Link>}
      </header>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}

      {canRecruit(user) && (
        <details className="create-job">
          <summary>Create a new job</summary>
          <div className="create-body">
            <form onSubmit={submit} className="stack">
              <div className="grid-2">
                <label>Job title
                  <input required minLength={3} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="Junior Python Backend Developer" />
                </label>
                <label>Required skills
                  <input value={form.required_skills} onChange={(e) => setForm({ ...form, required_skills: e.target.value })} placeholder="Python, SQL, Git" />
                </label>
              </div>
              <label>Job description
                <textarea rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="What the person will do, in job-related terms." />
              </label>
              <div className="grid-2">
                <label>Responsibilities
                  <textarea rows={2} value={form.responsibilities} onChange={(e) => setForm({ ...form, responsibilities: e.target.value })} />
                </label>
                <label>Preferred skills
                  <input value={form.preferred_skills} onChange={(e) => setForm({ ...form, preferred_skills: e.target.value })} placeholder="FastAPI, Docker" />
                </label>
              </div>
              <div className="grid-2">
                <label>Experience requirements
                  <input value={form.experience_requirements} onChange={(e) => setForm({ ...form, experience_requirements: e.target.value })} placeholder="Optional, job-related only" />
                </label>
                <label>Certifications
                  <input value={form.certifications} onChange={(e) => setForm({ ...form, certifications: e.target.value })} placeholder="Optional" />
                </label>
              </div>

              <div className="section-title">Screening criteria <span className="muted small">(3–5, measurable)</span></div>
              {form.criteria.map((c, i) => (
                <div className="criterion-editor" key={i}>
                  <input required minLength={2} value={c.name} placeholder="Criterion name" onChange={(e) => setCriterion(i, "name", e.target.value)} />
                  <select value={c.type} onChange={(e) => setCriterion(i, "type", e.target.value)}>
                    <option value="mandatory">Mandatory</option>
                    <option value="preferred">Preferred</option>
                  </select>
                  <input type="number" min="0.1" max="5" step="0.1" value={c.weight} onChange={(e) => setCriterion(i, "weight", e.target.value)} title="Weight" />
                  <input value={c.description} placeholder="What evidence would prove this?" onChange={(e) => setCriterion(i, "description", e.target.value)} />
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
              <p className="muted small mb-0">
                Deterministic policy checks reject protected attributes (age, gender, caste, marital
                status, nationality, disability). Wording warnings are advisory.
              </p>
            </form>
          </div>
        </details>
      )}

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>All jobs</h2>
            <p className="muted small mb-0">Open a job to see its pipeline, candidates and decisions.</p>
          </div>
          <button className="btn ghost small" onClick={load}>Refresh</button>
        </div>
        {!jobs.length && <div className="empty">No jobs yet.</div>}
        <div className="job-grid">
          {jobs.map((job) => {
            const runs = runsFor(job.id);
            const pending = runs.filter((r) => r.stage === "awaiting_review").length;
            const attention = runs.filter((r) => r.stage === "manual_review").length;
            const assessment = runs.filter((r) => r.stage === "assessment").length;
            const decided = runs.filter((r) => ["shortlist", "interview", "hold", "reject"].includes(r.stage)).length;
            return (
              <article className="job-card" key={job.id}>
                <div className="row space-between">
                  <h3><Link to={`/jobs/${job.id}`}>{job.title}</Link></h3>
                  <StatusBadge value={job.approval_status} />
                </div>
                <div className="job-meta">
                  Job #{job.id} · criteria v{job.version} · {runs.length} candidate{runs.length === 1 ? "" : "s"}
                  {pending > 0 && <> · <strong>{pending} awaiting review</strong></>}
                  {attention > 0 && <> · <strong>{attention} need attention</strong></>}
                  {assessment > 0 && <> · {assessment} assessment given</>}
                  {decided > 0 && <> · {decided} decided</>}
                </div>
                <ul className="criteria-list">
                  {job.criteria.map((c) => (
                    <li key={c.id}>
                      <span className={`dot ${c.type}`} />
                      <span>{c.name} <span className="muted small">· {c.type} · weight {c.weight}</span></span>
                    </li>
                  ))}
                </ul>
                {!!job.criteria_warnings?.length && (
                  <div className="alert warn small mb-0">
                    {job.criteria_warnings.map((w, i) => <div key={i}>{w.criterion}: {w.message}</div>)}
                  </div>
                )}

                {editingId === job.id && editForm && (
                  <div className="edit-job-panel stack" style={{ marginTop: 12 }}>
                    <div className="section-title">Edit job</div>
                    <label>Job title<input value={editForm.title} onChange={(e) => setEditForm({ ...editForm, title: e.target.value })} /></label>
                    <label>Description<textarea rows={2} value={editForm.description} onChange={(e) => setEditForm({ ...editForm, description: e.target.value })} /></label>
                    <div className="grid-2">
                      <label>Required skills<input value={editForm.required_skills} onChange={(e) => setEditForm({ ...editForm, required_skills: e.target.value })} /></label>
                      <label>Preferred skills<input value={editForm.preferred_skills} onChange={(e) => setEditForm({ ...editForm, preferred_skills: e.target.value })} /></label>
                    </div>
                    <div className="grid-2">
                      <label>Responsibilities<textarea rows={2} value={editForm.responsibilities} onChange={(e) => setEditForm({ ...editForm, responsibilities: e.target.value })} /></label>
                      <label>Experience<input value={editForm.experience_requirements} onChange={(e) => setEditForm({ ...editForm, experience_requirements: e.target.value })} /></label>
                    </div>
                    <label>Certifications<input value={editForm.certifications} onChange={(e) => setEditForm({ ...editForm, certifications: e.target.value })} /></label>
                    <div className="section-title">Criteria <span className="muted small">(changing criteria resets approval)</span></div>
                    {editForm.criteria.map((c, i) => (
                      <div className="criterion-editor" key={i}>
                        <input value={c.name} onChange={(e) => setEditCriterion(i, "name", e.target.value)} placeholder="Criterion name" />
                        <select value={c.type} onChange={(e) => setEditCriterion(i, "type", e.target.value)}>
                          <option value="mandatory">Mandatory</option><option value="preferred">Preferred</option>
                        </select>
                        <input type="number" min="0.1" max="5" step="0.1" value={c.weight} onChange={(e) => setEditCriterion(i, "weight", e.target.value)} />
                        <input value={c.description} onChange={(e) => setEditCriterion(i, "description", e.target.value)} placeholder="Description" />
                        {editForm.criteria.length > 3 && <button type="button" className="btn ghost small" onClick={() => setEditForm((f) => ({ ...f, criteria: f.criteria.filter((_, j) => j !== i) }))}>✕</button>}
                      </div>
                    ))}
                    <div className="row">
                      {editForm.criteria.length < 5 && <button type="button" className="btn ghost small" onClick={() => setEditForm((f) => ({ ...f, criteria: [...f.criteria, blankCriterion()] }))}>+ Add criterion</button>}
                      <button type="button" className="btn small" disabled={busy} onClick={() => saveEdit(job.id)}>{busy ? "Saving…" : "Save changes"}</button>
                      <button type="button" className="btn ghost small" onClick={() => { setEditingId(null); setEditForm(null); }}>Cancel</button>
                    </div>
                  </div>
                )}

                <div className="job-actions">
                  <Link className="btn ghost small" to={`/jobs/${job.id}`}>Open pipeline</Link>
                  {job.approval_status !== "approved" && canApproveCriteria(user) && (
                    <button className="btn small" onClick={() => approve(job.id)}>Approve criteria</button>
                  )}
                  {job.approval_status !== "approved" && !canApproveCriteria(user) && (
                    <span className="muted small">Awaiting hiring-manager approval</span>
                  )}
                  {canRecruit(user) && (
                    <>
                      <button className="btn ghost small" onClick={() => startEdit(job)}>Edit</button>
                      <button className="btn danger small" onClick={() => remove(job)}>Delete</button>
                    </>
                  )}
                </div>
                {job.approval_status === "approved" && job.approved_at && (
                  <div className="muted small">Approved {new Date(job.approved_at).toLocaleString()}</div>
                )}
              </article>
            );
          })}
        </div>
      </section>
    </div>
  );
}
