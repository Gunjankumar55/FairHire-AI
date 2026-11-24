import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";

export default function CandidateIntake({ user }) {
  const [jobs, setJobs] = useState([]);
  const [jobId, setJobId] = useState("");
  const [label, setLabel] = useState("Synthetic Candidate");
  const [file, setFile] = useState(null);
  const [resume, setResume] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    api("/jobs").then((rows) => {
      const approved = rows.filter((j) => j.approval_status === "approved");
      setJobs(approved);
      if (approved.length) setJobId(String(approved[0].id));
    }).catch((e) => setError(e.message));
  }, []);

  const upload = async (e) => {
    e.preventDefault();
    setError(""); setBusy(true); setResume(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("candidate_label", label);
      const data = await api("/resumes/upload", { method: "POST", form: fd });
      setResume(data);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };

  const start = async () => {
    setError(""); setBusy(true);
    try {
      const run = await api("/screenings", { method: "POST", body: { job_id: Number(jobId), resume_id: resume.id } });
      navigate(`/screening/${run.id}`);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };

  const selectedJob = jobs.find((j) => String(j.id) === String(jobId));

  if (user?.role !== "recruiter") {
    return (
      <div>
        <header className="page-head"><h1>Candidate Intake</h1></header>
        <div className="panel empty">Only a recruiter can upload resumes and start screening runs. You can inspect results under Screening.</div>
      </div>
    );
  }

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Candidate Intake</h1>
          <p className="muted">Upload one text-based PDF (max 5 pages, 5 MB) against an approved criteria version.</p>
        </div>
      </header>
      {error && <div className="alert error">{error}</div>}
      {!jobs.length && <div className="alert warn">No approved jobs yet. A hiring manager must approve criteria before a screening run can start.</div>}

      <div className="two-col">
        <section className="panel">
          <h2>Upload a resume</h2>
          <form className="stack" onSubmit={upload}>
            <label>Approved job
              <select value={jobId} onChange={(e) => { setJobId(e.target.value); setResume(null); }} required>
                <option value="">Select an approved job…</option>
                {jobs.map((j) => <option key={j.id} value={j.id}>{j.title} · v{j.version}</option>)}
              </select>
            </label>
            <label>Candidate label<input value={label} onChange={(e) => setLabel(e.target.value)} /></label>
            <label>Resume PDF<input type="file" accept="application/pdf,.pdf" onChange={(e) => setFile(e.target.files[0])} required /></label>
            <p className="muted small">Use synthetic resumes only. Text-based PDFs; scanned images are rejected because OCR is out of scope.</p>
            <button className="btn" disabled={busy || !file}>{busy ? "Uploading & parsing…" : "Upload PDF"}</button>
          </form>

          {resume && (
            <div className="result-box">
              <div className="row space-between">
                <h3>Parsed resume #{resume.id}</h3>
                <StatusBadge value={resume.parse_status} />
              </div>
              <dl className="facts">
                <div><dt>File</dt><dd>{resume.original_filename}</dd></div>
                <div><dt>Pages</dt><dd>{resume.page_count}</dd></div>
                <div><dt>Sections</dt><dd>{resume.sections.map((s) => s.name).join(", ")}</dd></div>
                <div><dt>Injection flags</dt><dd>{resume.injection_flags.length ? resume.injection_flags.join(", ") : "None"}</dd></div>
              </dl>
              {!!resume.injection_flags.length && (
                <div className="alert warn small">Suspicious instructions were detected. The resume is treated as untrusted data and will be escalated for human review.</div>
              )}
              <button className="btn" onClick={start} disabled={busy || !jobId}>
                {busy ? "Running RAG + assessment…" : "Start screening run"}
              </button>
            </div>
          )}
        </section>

        <section className="panel">
          <h2>Selected criteria {selectedJob ? `· version ${selectedJob.version}` : ""}</h2>
          {!selectedJob && <div className="empty">Select an approved job to see the criteria that will be used.</div>}
          {selectedJob && (
            <>
              <p className="muted">{selectedJob.description || "No description provided."}</p>
              <ol className="criteria-list numbered">
                {selectedJob.criteria.map((c) => (
                  <li key={c.id}>
                    <span className={`dot ${c.type}`} />
                    <span><strong>{c.name}</strong><br /><span className="muted small">{c.description || "No measurable description."} · {c.type} · weight {c.weight}</span></span>
                  </li>
                ))}
              </ol>
              <div className="muted small">Retrieval returns the top 3 chunks for each criterion. Missing evidence is recorded as Not Evidenced, never as a negative claim.</div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
