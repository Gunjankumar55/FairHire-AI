import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";
import { canApproveCriteria, canCloseJobs, canDeleteJobs, canRecruit, hasAnyRole } from "../utils/access.js";
import { formatIST } from "../utils/formatDate.js";

const blankCriterion = () => ({ name: "", type: "mandatory", description: "", weight: 1 });

// Built-in starting points for the create-job form. Selecting one only fills the fields; every
// value stays editable and nothing is saved until the recruiter submits the form.
const ROLE_TEMPLATES = [
  {
    key: "junior-python",
    name: "Junior Python Backend Developer",
    title: "Junior Python Backend Developer",
    required_skills: "Python, REST APIs, SQL, Git",
    description:
      "Build and maintain backend services and HTTP APIs in Python. Work with relational databases, write tested code, and collaborate with senior engineers to ship reliable features.",
    responsibilities:
      "- Build backend services and REST endpoints in Python.\n- Write and maintain SQL queries and simple schema changes.\n- Write unit tests and fix defects found in review or testing.\n- Use Git for version control and participate in code reviews.\n- Document APIs and operational steps for the team.",
    preferred_skills: "FastAPI, Docker, PostgreSQL, pytest, basic CI/CD",
    experience_requirements:
      "0–2 years of professional or project experience building backend services in Python. Strong fundamentals and evidence of working code are acceptable in place of formal experience.",
    certifications:
      "Optional. Any relevant Python or cloud certification is a plus, not a requirement.",
    criteria: [
      { name: "Python programming", type: "mandatory", description: "Build backend services in Python.", weight: 1 },
      { name: "REST API development", type: "mandatory", description: "Design and implement HTTP APIs.", weight: 1 },
      { name: "SQL", type: "mandatory", description: "Write queries and design simple schemas.", weight: 1 },
      { name: "Testing and Git workflow", type: "preferred", description: "Write tests and use Git for version control.", weight: 0.5 },
      { name: "FastAPI or Docker", type: "preferred", description: "Build or package services with FastAPI or Docker.", weight: 0.5 },
    ],
  },
  {
    key: "java-developer",
    name: "Java Developer",
    title: "Java Developer",
    required_skills: "Java, Spring Boot, REST APIs, SQL, Git",
    description:
      "Design, build, and maintain Java services and REST APIs using Spring Boot. Work with relational databases, write tested code, and contribute to reliable, maintainable backend systems.",
    responsibilities:
      "- Develop Java services and REST APIs using Spring Boot.\n- Design and implement data access with SQL and relational databases.\n- Write unit and integration tests and resolve defects.\n- Participate in code reviews and follow version-control practices.\n- Troubleshoot production issues and document fixes.",
    preferred_skills: "Microservices, Docker, Kubernetes, JUnit, Maven or Gradle, CI/CD",
    experience_requirements:
      "1–3 years of experience building Java backend services, or equivalent project work demonstrating Spring Boot and API development.",
    certifications: "Optional. Java, Spring, or cloud certifications are a plus.",
    criteria: [
      { name: "Java programming", type: "mandatory", description: "Build backend services in Java.", weight: 1 },
      { name: "Spring Boot", type: "mandatory", description: "Develop services and APIs with Spring Boot.", weight: 1 },
      { name: "REST API development", type: "mandatory", description: "Design and implement HTTP APIs.", weight: 1 },
      { name: "SQL and relational databases", type: "mandatory", description: "Write queries and model relational data.", weight: 1 },
      { name: "Docker or CI/CD", type: "preferred", description: "Package or deploy services using Docker or CI/CD pipelines.", weight: 0.5 },
    ],
  },
  {
    key: "junior-data-analyst",
    name: "Junior Data Analyst",
    title: "Junior Data Analyst",
    required_skills: "SQL, Excel, data visualization, basic statistics",
    description:
      "Collect, clean, and analyze data to answer business questions. Build clear reports and dashboards, write SQL queries, and communicate findings to non-technical stakeholders.",
    responsibilities:
      "- Write SQL queries to extract and validate data.\n- Clean and prepare datasets for analysis.\n- Build reports and dashboards for business stakeholders.\n- Summarize findings in clear written and visual formats.\n- Check data quality and document assumptions.",
    preferred_skills: "Python (pandas), Power BI, Tableau, Looker, A/B testing basics",
    experience_requirements:
      "0–2 years of experience in data analysis, internships, or academic projects using SQL and spreadsheets. A portfolio of analysis work is welcome.",
    certifications:
      "Optional. Analytics, SQL, Power BI, or Tableau certifications are a plus.",
    criteria: [
      { name: "SQL querying", type: "mandatory", description: "Extract and validate data with SQL.", weight: 1 },
      { name: "Data cleaning and preparation", type: "mandatory", description: "Clean and prepare datasets for analysis.", weight: 1 },
      { name: "Data visualization and reporting", type: "mandatory", description: "Build clear reports or dashboards.", weight: 1 },
      { name: "Basic statistics", type: "preferred", description: "Apply descriptive statistics to business questions.", weight: 0.5 },
      { name: "Python or BI tools", type: "preferred", description: "Analyze data with Python or a BI tool such as Power BI or Tableau.", weight: 0.5 },
    ],
  },
];

export default function Jobs({ user }) {
  const [jobs, setJobs] = useState([]);
  const [screenings, setScreenings] = useState([]);
  const [templates, setTemplates] = useState([]);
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
    Promise.all([api("/jobs"), api("/screenings"), api("/criteria-templates")])
      .then(([jobRows, runRows, templateRows]) => {
        setJobs(jobRows);
        setScreenings(runRows);
        setTemplates(templateRows);
      })
      .catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  const latestTemplates = Object.values(
    templates.reduce((groups, template) => {
      const current = groups[template.name];
      if (!current || template.version > current.version) groups[template.name] = template;
      return groups;
    }, {})
  ).sort((a, b) => a.name.localeCompare(b.name));

  const applyTemplate = (template) => {
    setForm((current) => ({
      ...current,
      criteria: template.criteria.map((criterion) => ({
        name: criterion.name,
        type: criterion.type,
        description: criterion.description || "",
        weight: criterion.weight ?? 1,
      })),
    }));
    setNotice(`Loaded rubric "${template.name}" v${template.version}. Adjust the job details before creating it.`);
    const panel = document.querySelector(".create-job");
    if (panel) panel.open = true;
  };

  const applyRoleTemplate = (key) => {
    if (!key) return;
    const template = ROLE_TEMPLATES.find((item) => item.key === key);
    if (!template) return;
    setForm((current) => ({
      ...current,
      title: template.title,
      description: template.description,
      responsibilities: template.responsibilities,
      required_skills: template.required_skills,
      preferred_skills: template.preferred_skills,
      experience_requirements: template.experience_requirements,
      certifications: template.certifications,
      criteria: template.criteria.map((criterion) => ({ ...criterion })),
    }));
    setNotice(
      `Loaded the ${template.name} template into the form. Every field stays editable, so change anything before creating the job.`
    );
  };

  const clearForm = () => {
    setForm({
      title: "",
      description: "",
      responsibilities: "",
      required_skills: "",
      preferred_skills: "",
      experience_requirements: "",
      certifications: "",
      criteria: [blankCriterion(), blankCriterion(), blankCriterion()],
    });
    setNotice("Cleared the form. You can start again or pick another role template.");
  };

  const saveAsTemplate = async (job) => {
    const name = window.prompt(
      "Save this approved criterion set as a reusable template. Template name:",
      job.title
    );
    if (!name?.trim()) return;
    setError(""); setNotice("");
    try {
      const created = await api(`/criteria-templates/from-job/${job.id}`, {
        method: "POST",
        body: { name: name.trim(), description: job.description || "" },
      });
      setNotice(`Saved rubric "${created.name}" version ${created.version}.`);
      load();
    } catch (e) { setError(e.message); }
  };

  const deleteTemplate = async (template) => {
    const versionCount = templates.filter((row) => row.name === template.name).length;
    if (!window.confirm(
      `Delete "${template.name}" and all ${versionCount} saved version${versionCount === 1 ? "" : "s"}?\n\nExisting jobs and screening history will not be changed.`
    )) return;
    setError(""); setNotice(""); setBusy(true);
    try {
      await api(`/criteria-templates/${template.id}`, { method: "DELETE" });
      setNotice(`Deleted rubric "${template.name}" and its saved versions.`);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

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

  const toggleStatus = async (job) => {
    const closing = job.status !== "closed";
    const message = closing
      ? `Close "${job.title}"?\n\nNo new candidates or screenings can be added until it is reopened. Existing candidates and decisions stay available.`
      : `Reopen "${job.title}"? New candidates and screenings can be added again.`;
    if (!window.confirm(message)) return;
    setError(""); setNotice("");
    try {
      const updated = await api(`/jobs/${job.id}/${closing ? "close" : "reopen"}`, { method: "POST" });
      setNotice(`Job "${updated.title}" ${updated.status === "closed" ? "closed" : "reopened"}.`);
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
      const currentJob = jobs.find((job) => job.id === jobId);
      const payload = {
        title: editForm.title.trim(),
        description: editForm.description,
        responsibilities: editForm.responsibilities,
        required_skills: editForm.required_skills,
        preferred_skills: editForm.preferred_skills,
        experience_requirements: editForm.experience_requirements,
        certifications: editForm.certifications,
        criteria: editForm.criteria.map((c) => ({
          name: c.name.trim(),
          type: c.type,
          description: c.description,
          weight: Number(c.weight) || 1,
        })),
      };
      const normalizeCriteria = (criteria) => criteria.map((c) => ({
        name: c.name.trim(),
        type: c.type,
        description: c.description,
        weight: Number(c.weight),
      }));
      const criteriaChanged = JSON.stringify(normalizeCriteria(editForm.criteria)) !==
        JSON.stringify(normalizeCriteria(currentJob?.criteria || []));
      const updated = await api(`/jobs/${jobId}`, { method: "PUT", body: payload });
      setNotice(criteriaChanged
        ? `Criteria changed. Hiring manager approval is required for major version v${updated.version}.`
        : updated.version !== currentJob?.version
          ? `Job details updated as minor version v${updated.version}. Existing criteria approval remains valid.`
          : updated.approval_status === "pending"
            ? "Job details updated. The criteria are still waiting for hiring-manager approval."
            : "Job details updated.");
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
              <div className="template-picker role-template-picker">
                <label>Start from a role template
                  <select
                    value=""
                    onChange={(event) => applyRoleTemplate(event.target.value)}
                  >
                    <option value="">Choose a role template…</option>
                    {ROLE_TEMPLATES.map((template) => (
                      <option key={template.key} value={template.key}>{template.name}</option>
                    ))}
                  </select>
                </label>
                <button type="button" className="btn ghost small" onClick={clearForm}>Clear form</button>
              </div>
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
              {!!latestTemplates.length && (
                <div className="template-picker">
                  <label>Start from an approved rubric
                    <select
                      value=""
                      onChange={(event) => {
                        const picked = latestTemplates.find(
                          (template) => String(template.id) === event.target.value
                        );
                        if (picked) applyTemplate(picked);
                      }}
                    >
                      <option value="">Choose a template…</option>
                      {latestTemplates.map((template) => (
                        <option key={template.id} value={template.id}>
                          {template.name} · v{template.version}
                        </option>
                      ))}
                    </select>
                  </label>
                  <span className="muted small">
                    Rubrics come from approved criteria and keep their version history.
                  </span>
                </div>
              )}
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
            const decided = runs.filter((r) => ["shortlist", "interview", "selected", "hold", "reject"].includes(r.stage)).length;
            return (
              <article className={`job-card ${editingId === job.id ? "editing" : ""}`} key={job.id}>
                <div className="row space-between">
                  <h3><Link to={`/jobs/${job.id}`}>{job.title}</Link></h3>
                  <div className="row" style={{ gap: 6 }}>
                    {job.status === "closed" && <StatusBadge value="closed" />}
                    <StatusBadge value={job.approval_status} />
                  </div>
                </div>
                <div className="job-meta">
                  Job #{job.id} · v{job.version} · {runs.length} candidate{runs.length === 1 ? "" : "s"}
                  {pending > 0 && <> · <strong>{pending} awaiting review</strong></>}
                  {attention > 0 && <> · <strong>{attention} need attention</strong></>}
                  {decided > 0 && <> · {decided} decided</>}
                </div>
                <strong className="small">
                  {job.approval_status === "approved" ? "Approved criteria" : "Criteria to be approved"}
                </strong>
                <ul className="criteria-list">
                  {job.criteria.map((c) => (
                    <li key={c.id}>
                      <span className={`dot ${c.type}`} />
                      <span>
                        <strong>{c.name}</strong> <span className="muted small">· {c.type} · weight {c.weight}</span>
                        <div className="muted small">{c.description || "No measurable description provided."}</div>
                      </span>
                    </li>
                  ))}
                </ul>
                {!!job.criteria_warnings?.length && (
                  <div className="alert warn small mb-0">
                    {job.criteria_warnings.map((w, i) => <div key={i}>{w.criterion}: {w.message}</div>)}
                  </div>
                )}

                {editingId === job.id && editForm && (
                  <form className="edit-job-panel stack" style={{ marginTop: 12 }}
                        onSubmit={(e) => { e.preventDefault(); saveEdit(job.id); }}>
                    <div className="section-title">Edit job</div>
                    <label>Job title<input required minLength={3} value={editForm.title} onChange={(e) => setEditForm({ ...editForm, title: e.target.value })} /></label>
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
                        <input required minLength={2} value={c.name} onChange={(e) => setEditCriterion(i, "name", e.target.value)} placeholder="Criterion name" />
                        <select value={c.type} onChange={(e) => setEditCriterion(i, "type", e.target.value)}>
                          <option value="mandatory">Mandatory</option><option value="preferred">Preferred</option>
                        </select>
                        <input type="number" min="0.1" max="5" step="0.1" required value={c.weight} onChange={(e) => setEditCriterion(i, "weight", e.target.value)} />
                        <input value={c.description} onChange={(e) => setEditCriterion(i, "description", e.target.value)} placeholder="Description" />
                        {editForm.criteria.length > 3 && <button type="button" className="btn ghost small" onClick={() => setEditForm((f) => ({ ...f, criteria: f.criteria.filter((_, j) => j !== i) }))}>✕</button>}
                      </div>
                    ))}
                    <div className="row">
                      {editForm.criteria.length < 5 && <button type="button" className="btn ghost small" onClick={() => setEditForm((f) => ({ ...f, criteria: [...f.criteria, blankCriterion()] }))}>+ Add criterion</button>}
                      <button type="submit" className="btn small" disabled={busy}>{busy ? "Saving…" : "Save changes"}</button>
                      <button type="button" className="btn ghost small" onClick={() => { setEditingId(null); setEditForm(null); }}>Cancel</button>
                    </div>
                  </form>
                )}

                <div className="job-actions">
                  <Link className="btn ghost small" to={`/jobs/${job.id}`}>Open pipeline</Link>
                  <Link className="btn ghost small" to={`/jobs/${job.id}/board`}>Board</Link>
                  {job.approval_status !== "approved" && canApproveCriteria(user) && (
                    <button className="btn small" onClick={() => approve(job.id)}>Approve job criteria</button>
                  )}
                  {job.approval_status !== "approved" && !canApproveCriteria(user) && (
                    <span className="muted small">Awaiting hiring-manager approval</span>
                  )}
                  {canRecruit(user) && job.approval_status === "approved" && (
                    <button className="btn ghost small" onClick={() => saveAsTemplate(job)}>
                      Save rubric
                    </button>
                  )}
                  {canRecruit(user) && (
                    <button className="btn ghost small" onClick={() => startEdit(job)}>Edit</button>
                  )}
                  {canCloseJobs(user) && (
                    <button className="btn ghost small" onClick={() => toggleStatus(job)}>
                      {job.status === "closed" ? "Reopen job" : "Close job"}
                    </button>
                  )}
                  {canDeleteJobs(user) && (
                    <button className="btn danger small" onClick={() => remove(job)}>Delete</button>
                  )}
                </div>
                {job.approval_status === "approved" && job.approved_at && (
                  <div className="muted small">Approved {formatIST(job.approved_at)}</div>
                )}
              </article>
            );
          })}
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Rubric template library</h2>
            <p className="muted small mb-0">
              Approved criterion sets saved for reuse. Saving the same name again creates a new
              version. Deleting a template removes all of its saved versions, not existing job criteria.
            </p>
          </div>
          <span className="pill">{latestTemplates.length} template{latestTemplates.length === 1 ? "" : "s"}</span>
        </div>
        {!latestTemplates.length && (
          <div className="empty">
            No saved rubrics yet. Open an approved job and choose <strong>Save rubric</strong>.
          </div>
        )}
        {!!latestTemplates.length && (
          <div className="template-grid">
            {latestTemplates.map((template) => (
              <article className="template-card" key={template.name}>
                <div className="row space-between">
                  <strong>{template.name}</strong>
                  <span className="badge slate">v{template.version}</span>
                </div>
                {template.description && <p className="muted small">{template.description}</p>}
                <ul className="criteria-list">
                  {template.criteria.map((criterion, index) => (
                    <li key={index}>
                      <span className={`dot ${criterion.type}`} />
                      <span>{criterion.name} <span className="muted small">· {criterion.type}</span></span>
                    </li>
                  ))}
                </ul>
                <div className="row">
                  <button className="btn ghost small" onClick={() => applyTemplate(template)}>
                    Use in new job
                  </button>
                  {hasAnyRole(user, ["recruiter", "hiring_manager"]) && (
                    <button className="btn danger small" disabled={busy} onClick={() => deleteTemplate(template)}>
                      Delete template
                    </button>
                  )}
                  <span className="muted small">
                    Approved {template.approved_by || "by a hiring manager"}
                  </span>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
