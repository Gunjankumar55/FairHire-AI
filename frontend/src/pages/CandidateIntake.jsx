import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api.js";
import { canRecruit } from "../utils/access.js";

export default function CandidateIntake({ user }) {
  const [jobs, setJobs] = useState([]);
  const [jobId, setJobId] = useState("");
  const [files, setFiles] = useState([]);
  const [results, setResults] = useState(null);
  const [pendingApplications, setPendingApplications] = useState([]);
  const [pendingRefresh, setPendingRefresh] = useState(0);
  const [excludedIds, setExcludedIds] = useState([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [fileError, setFileError] = useState("");
  const [params] = useSearchParams();
  const wantedJob = params.get("job");
  const navigate = useNavigate();
  // Links are auto-extracted from resume text; manual entry removed for a cleaner intake flow.

  useEffect(() => {
    api("/jobs").then((rows) => {
      const approved = rows.filter((j) => j.approval_status === "approved" && j.status !== "closed");
      setJobs(approved);
      if (wantedJob && approved.some((j) => String(j.id) === wantedJob)) setJobId(wantedJob);
      else if (approved.length) setJobId(String(approved[0].id));
    }).catch((e) => setError(e.message));
  }, [wantedJob]);

  const selectedJob = useMemo(() => jobs.find((j) => String(j.id) === String(jobId)), [jobs, jobId]);
  const includedApplications = useMemo(
    () => pendingApplications.filter((row) => !excludedIds.includes(row.application_id)),
    [pendingApplications, excludedIds],
  );
  const excludedApplications = useMemo(
    () => pendingApplications.filter((row) => excludedIds.includes(row.application_id)),
    [pendingApplications, excludedIds],
  );

  useEffect(() => {
    setExcludedIds([]);
  }, [jobId]);

  useEffect(() => {
    if (!jobId) {
      setPendingApplications([]);
      return undefined;
    }
    let active = true;
    api(`/resumes/pending-screening?job_id=${encodeURIComponent(jobId)}`)
      .then((rows) => { if (active) setPendingApplications(rows); })
      .catch((e) => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [jobId, pendingRefresh]);

  const addFiles = (list) => {
    const incomingAll = Array.from(list || []);
    const incoming = incomingAll.filter((f) => f.name.toLowerCase().endsWith(".pdf"));
    const rejected = incomingAll.filter((f) => !f.name.toLowerCase().endsWith(".pdf"));
    setFiles((current) => [...current, ...incoming]);
    setFileError(rejected.length
      ? `Only PDF resumes can be uploaded. Please remove: ${rejected.map((f) => f.name).join(", ")}.`
      : "");
    setResults(null);
    setError("");
    setNotice("");
  };

  const upload = async (e) => {
    e.preventDefault();
    if (!files.length) return;
    setError(""); setNotice(""); setBusy(true); setResults(null);
    try {
      const fd = new FormData();
      files.forEach((file) => fd.append("files", file));
      fd.append("job_id", jobId);
      const data = await api("/resumes/upload-batch", { method: "POST", form: fd });
      setResults(data);
      setPendingRefresh((value) => value + 1);
      if (data.uploaded.length) {
        setNotice(`${data.uploaded.length} resume${data.uploaded.length === 1 ? "" : "s"} parsed and ready for screening.`);
      }
      if (data.failed.length) {
        setError(`${data.failed.length} file${data.failed.length === 1 ? "" : "s"} could not be processed.`);
      }
      setFiles([]);
      setFileError("");
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };

  const toggleExcluded = (applicationId) => {
    setExcludedIds((current) => (
      current.includes(applicationId)
        ? current.filter((id) => id !== applicationId)
        : [...current, applicationId]
    ));
  };

  const startAll = async () => {
    if (!includedApplications.length || !jobId) return;
    const screeningJobId = jobId;
    const applications = includedApplications;
    setError(""); setNotice(""); setBusy(true);
    const errors = [];
    let done = 0;
    for (const application of applications) {
      setProgress({ done, total: applications.length, name: application.candidate_label });
      try {
        await api("/screenings", {
          method: "POST",
          body: { job_id: Number(screeningJobId), resume_id: application.resume_id },
        });
      } catch (err) {
        errors.push(`${application.original_filename}: ${err.message}`);
      }
      done += 1;
      setProgress({ done, total: applications.length, name: application.candidate_label });
    }
    setBusy(false);
    setPendingRefresh((value) => value + 1);
    if (errors.length) {
      setError(`Some screenings failed: ${errors.join(" · ")}`);
      setNotice("Successful runs are waiting for review.");
    } else {
      navigate(`/jobs/${screeningJobId}`);
    }
  };

  if (!canRecruit(user)) {
    return (
      <div>
        <header className="page-head"><h1>Candidates</h1></header>
        <div className="panel empty">
          Only a recruiter can upload resumes and start screening runs. You can inspect every candidate
          and decision from <Link to="/jobs">Jobs</Link> or <Link to="/screening">Screening runs</Link>.
        </div>
      </div>
    );
  }

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Candidates</h1>
          <p>
            Add several resumes at once against one approved criteria version. Each candidate gets
            their own run, evidence and human decision.
          </p>
        </div>
        {selectedJob && <Link className="btn ghost" to={`/jobs/${selectedJob.id}`}>Open job pipeline</Link>}
      </header>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}
      {!jobs.length && (
        <div className="alert warn">
          No approved jobs yet. A hiring manager must approve criteria before a screening run can start.
        </div>
      )}

      <div className="two-col">
        <section className="panel">
          <h2>Upload resumes</h2>
          <form className="stack" onSubmit={upload}>
            <label>Approved job
              <select value={jobId} onChange={(e) => { setJobId(e.target.value); setResults(null); }} required>
                <option value="">Select an approved job…</option>
                {jobs.map((j) => <option key={j.id} value={j.id}>{j.title} · v{j.version}</option>)}
              </select>
            </label>

            <div
              className="dropzone"
              onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files); }}
              style={dragging ? { borderColor: "var(--accent)", background: "var(--accent-soft)" } : undefined}
            >
              <strong>Drop PDF resumes here</strong> or choose files below.
              <div className="small" style={{ marginTop: 6 }}>Text-based PDFs only · max 5 pages and 5 MB each · synthetic data only</div>
              <input
                type="file"
                accept=".pdf,application/pdf"
                multiple
                onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }}
                style={{ marginTop: 14 }}
              />
            </div>
            {fileError && <div className="upload-reject" role="alert">{fileError}</div>}

            {!!files.length && (
              <div className="upload-results">
                {files.map((f, index) => (
                  <div className="upload-row" key={`${f.name}-${f.size}-${index}`}>
                    <span>{f.name} <span className="muted small">· {(f.size / 1024).toFixed(0)} KB</span></span>
                    <button type="button" className="btn ghost tiny" onClick={() => setFiles((all) => all.filter((x) => x !== f))}>Remove</button>
                  </div>
                ))}
              </div>
            )}

            <div className="row">
              <button className="btn" disabled={busy || !files.length || !jobId}>
                {busy ? "Parsing…" : `Upload ${files.length || ""} resume${files.length === 1 ? "" : "s"}`}
              </button>
              {!!files.length && <button type="button" className="btn ghost" onClick={() => setFiles([])}>Clear</button>}
            </div>
            <p className="muted small mb-0">
              Candidate labels are read from the resume text when possible, with the filename as a
              fallback. Suspicious instructions inside a resume are flagged and escalated, never obeyed.
            </p>
          </form>

          {!!results?.failed?.length && (
            <div className="result-box" style={{ marginTop: 18, borderTop: "1px solid var(--line)", paddingTop: 16 }}>
              <div className="row space-between">
                <h3 className="mb-0">Files not uploaded</h3>
                <span className="pill">{results.failed.length}</span>
              </div>
              <div className="upload-results">
                {results.failed.map((f, index) => (
                  <div className="upload-row bad" key={`${f.filename}-${index}`}>
                    <span><strong>{f.filename}</strong><div className="small">{f.message}</div></span>
                    <span className="badge red">{f.code}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {!!pendingApplications.length && (
            <div className="result-box" style={{ marginTop: 18, borderTop: "1px solid var(--line)", paddingTop: 16 }}>
              <div className="row space-between">
                <h3 className="mb-0">Resumes parsed and ready for screening</h3>
                <span className="pill">{includedApplications.length} of {pendingApplications.length}</span>
              </div>
              <div className="upload-results">
                {includedApplications.map((application) => (
                    <div className="upload-row portal-row" key={application.application_id}>
                      <span>
                        <strong>{application.candidate_label}</strong>
                        {application.page_count ? (
                          <span className="muted small"> · {application.page_count} page{application.page_count === 1 ? "" : "s"}</span>
                        ) : null}
                        {application.application_source === "job_link" ? (
                          <div className="portal-status-line">
                            <span className="badge blue">Applied via link</span>
                          </div>
                        ) : null}
                        {application.applicant_note ? (
                          <details className="candidate-note">
                            <summary>Candidate note</summary>
                            <p>{application.applicant_note}</p>
                          </details>
                        ) : null}
                      </span>
                      <span className="portal-row-actions">
                        <button
                          type="button"
                          className="candidate-exclude"
                          disabled={busy}
                          aria-label="Remove this candidate from the screening run"
                          title="Remove from this screening"
                          onClick={() => toggleExcluded(application.application_id)}
                        >
                          ×
                        </button>
                        {application.parse_status === "flagged" ? (
                          <span className="badge amber">Parsed · flagged for review</span>
                        ) : (
                          <span className="badge green">Parsed · ready for screening</span>
                        )}
                      </span>
                    </div>
                ))}
                {!includedApplications.length && (
                  <p className="muted small mb-0">No candidates remain in this screening selection.</p>
                )}
              </div>
              <div style={{ marginTop: 14 }}>
                <button
                  className="btn"
                  disabled={busy || !jobId || !includedApplications.length}
                  onClick={startAll}
                >
                  {busy ? "Running screenings…" : `Start screening for ${includedApplications.length} candidate${includedApplications.length === 1 ? "" : "s"}`}
                </button>
                {!!excludedApplications.length && (
                  <details className="excluded-candidate-list">
                    <summary>
                      {excludedApplications.length} candidate{excludedApplications.length === 1 ? "" : "s"} removed from this screening
                    </summary>
                    <div className="excluded-candidate-items">
                      {excludedApplications.map((application) => (
                        <div className="row space-between" key={application.application_id}>
                          <span>{application.candidate_label}</span>
                          <button
                            type="button"
                            className="btn ghost tiny"
                            disabled={busy}
                            onClick={() => toggleExcluded(application.application_id)}
                          >
                            Restore
                          </button>
                        </div>
                      ))}
                    </div>
                  </details>
                )}
                {progress && (
                  <>
                    <div className="progress-line">
                      <div style={{ width: `${Math.round((progress.done / Math.max(progress.total, 1)) * 100)}%` }} />
                    </div>
                    <p className="muted small" style={{ marginTop: 6 }}>
                      {progress.done} of {progress.total} complete · {progress.name}
                    </p>
                  </>
                )}
              </div>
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
                    <strong>{c.name}</strong> <span className={`tag ${c.type}`}>{c.type}</span>
                    <div className="muted small">{c.description || "No measurable description."} · weight {c.weight}</div>
                  </li>
                ))}
              </ol>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
