import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";
import ProfileLinks from "../components/ProfileLinks.jsx";

export default function CandidateIntake({ user }) {
  const [jobs, setJobs] = useState([]);
  const [jobId, setJobId] = useState("");
  const [files, setFiles] = useState([]);
  const [results, setResults] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [linkDrafts, setLinkDrafts] = useState({});
  const [linkBusy, setLinkBusy] = useState("");

  useEffect(() => {
    api("/jobs").then((rows) => {
      const approved = rows.filter((j) => j.approval_status === "approved");
      setJobs(approved);
      const wanted = params.get("job");
      if (wanted && approved.some((j) => String(j.id) === wanted)) setJobId(wanted);
      else if (approved.length) setJobId(String(approved[0].id));
    }).catch((e) => setError(e.message));
  }, []);

  const selectedJob = useMemo(() => jobs.find((j) => String(j.id) === String(jobId)), [jobs, jobId]);

  const addFiles = (list) => {
    const incoming = Array.from(list || []).filter((f) => f.name.toLowerCase().endsWith(".pdf"));
    setFiles((current) => {
      const seen = new Set(current.map((f) => `${f.name}-${f.size}`));
      return [...current, ...incoming.filter((f) => !seen.has(`${f.name}-${f.size}`))];
    });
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
      const data = await api("/resumes/upload-batch", { method: "POST", form: fd });
      setResults(data);
      if (data.uploaded.length) {
        setNotice(`${data.uploaded.length} resume${data.uploaded.length === 1 ? "" : "s"} parsed and ready.`);
      }
      if (data.failed.length) {
        setError(`${data.failed.length} file${data.failed.length === 1 ? "" : "s"} could not be processed.`);
      }
      setFiles([]);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };

  const addLink = async (resume) => {
    const draft = linkDrafts[resume.id] || { type: "github", url: "" };
    if (!draft.url.trim()) return;
    setLinkBusy(String(resume.id));
    setError(""); setNotice("");
    try {
      const existing = (resume.links || []).map((l) => ({ type: l.type, url: l.url }));
      const updated = await api(`/resumes/${resume.id}/links`, {
        method: "PUT",
        body: { links: [...existing, { type: draft.type, url: draft.url.trim() }].slice(0, 6) },
      });
      setResults((current) => current && {
        ...current,
        uploaded: current.uploaded.map((r) => (r.id === updated.id ? updated : r)),
      });
      setLinkDrafts((d) => ({ ...d, [resume.id]: { type: draft.type, url: "" } }));
      setNotice("Profile link saved. It is shown for manual review and never used in scoring.");
    } catch (e) { setError(e.message); }
    finally { setLinkBusy(""); }
  };

  const startAll = async () => {    if (!results?.uploaded?.length || !jobId) return;
    setError(""); setNotice(""); setBusy(true);
    const errors = [];
    let done = 0;
    for (const resume of results.uploaded) {
      setProgress({ done, total: results.uploaded.length, name: resume.original_filename });
      try {
        await api("/screenings", {
          method: "POST",
          body: { job_id: Number(jobId), resume_id: resume.id },
        });
      } catch (err) {
        errors.push(`${resume.original_filename}: ${err.message}`);
      }
      done += 1;
      setProgress({ done, total: results.uploaded.length, name: resume.original_filename });
    }
    setBusy(false);
    if (errors.length) {
      setError(`Some screenings failed: ${errors.join(" · ")}`);
      setNotice("Successful runs are waiting for review.");
    } else {
      navigate(`/jobs/${jobId}`);
    }
  };

  if (user?.role !== "recruiter") {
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
              <div className="small" style={{ marginTop: 6 }}>Text-based PDFs · max 5 pages and 5 MB each · synthetic data only</div>
              <input
                type="file"
                accept="application/pdf,.pdf"
                multiple
                onChange={(e) => addFiles(e.target.files)}
                style={{ marginTop: 14 }}
              />
            </div>

            {!!files.length && (
              <div className="upload-results">
                {files.map((f) => (
                  <div className="upload-row" key={`${f.name}-${f.size}`}>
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
              Candidate labels are derived from the filenames. Suspicious instructions inside a resume are
              flagged and escalated, never obeyed.
            </p>
          </form>

          {results && (
            <div className="result-box" style={{ marginTop: 18, borderTop: "1px solid var(--line)", paddingTop: 16 }}>
              <div className="row space-between">
                <h3 className="mb-0">Parsed resumes</h3>
                <span className="pill">{results.uploaded.length} ready</span>
              </div>
              <div className="upload-results">
                {results.uploaded.map((r) => {
                  const draft = linkDrafts[r.id] || { type: "github", url: "" };
                  return (
                  <div key={r.id}>
                    <div className="upload-row">
                      <span>
                        <strong>{r.candidate_label}</strong>
                        <span className="muted small"> · {r.original_filename} · {r.page_count} page(s)</span>
                        <div style={{ marginTop: 6 }}><ProfileLinks links={r.links} compact /></div>
                      </span>
                      <StatusBadge value={r.parse_status} />
                    </div>
                    <div className="row small" style={{ gap: 6, margin: "0 0 10px 2px", flexWrap: "wrap" }}>
                      <select
                        value={draft.type}
                        onChange={(e) => setLinkDrafts((d) => ({ ...d, [r.id]: { ...draft, type: e.target.value } }))}
                        style={{ maxWidth: 130 }}
                      >
                        <option value="github">GitHub</option>
                        <option value="linkedin">LinkedIn</option>
                        <option value="portfolio">Portfolio</option>
                      </select>
                      <input
                        value={draft.url}
                        onChange={(e) => setLinkDrafts((d) => ({ ...d, [r.id]: { ...draft, url: e.target.value } }))}
                        placeholder="https://… (optional recruiter-supplied link)"
                        style={{ flex: 1, minWidth: 220 }}
                      />
                      <button type="button" className="btn ghost tiny" disabled={linkBusy === String(r.id) || !draft.url.trim()}
                              onClick={() => addLink(r)}>
                        {linkBusy === String(r.id) ? "Saving…" : "Add link"}
                      </button>
                    </div>
                  </div>
                  );
                })}
                {results.failed.map((f) => (
                  <div className="upload-row bad" key={f.filename}>
                    <span><strong>{f.filename}</strong><div className="small">{f.message}</div></span>
                    <span className="badge red">{f.code}</span>
                  </div>
                ))}
              </div>

              {!!results.uploaded.length && (
                <div style={{ marginTop: 14 }}>
                  <button className="btn" disabled={busy || !jobId} onClick={startAll}>
                    {busy ? "Running screenings…" : `Start screening for ${results.uploaded.length} candidate${results.uploaded.length === 1 ? "" : "s"}`}
                  </button>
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
              )}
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
              <div className="callout-note">
                Retrieval returns the top 3 chunks per criterion. Missing evidence is recorded as
                “Not Evidenced”, never as a negative claim. Every run pauses for the recruiter.
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
