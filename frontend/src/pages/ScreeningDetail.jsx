import React, { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, fetchBlob } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";
import ProfileLinks from "../components/ProfileLinks.jsx";

const tabs = [
  ["assessment", "Assessment"],
  ["evidence", "Evidence & source"],
  ["resume", "Resume PDF"],
  ["review", "Human review"],
  ["report", "Final report"],
];

const statusClass = {
  "Evidenced": "evidenced",
  "Partially Evidenced": "partial",
  "Not Evidenced": "missing",
};

function Confidence({ value }) {
  const pct = Math.round((value || 0) * 100);
  const tone = pct >= 70 ? "green" : pct >= 50 ? "amber" : "red";
  return <span className={`confidence ${tone}`}>{pct}% confidence</span>;
}

export default function ScreeningDetail({ user }) {
  const { id } = useParams();
  const [run, setRun] = useState(null);
  const [tab, setTab] = useState("assessment");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [report, setReport] = useState(null);
  const [reportError, setReportError] = useState("");
  const [review, setReview] = useState({ action: "accept", final_decision: "interview", rationale: "" });
  const [busy, setBusy] = useState(false);
  const [pdfUrl, setPdfUrl] = useState("");
  const [pdfError, setPdfError] = useState("");
  const [outreach, setOutreach] = useState({ recipient: "", note: "" });
  const [draft, setDraft] = useState(null);
  const [outreachMsg, setOutreachMsg] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [outreachBusy, setOutreachBusy] = useState(false);

  const load = () => api(`/screenings/${id}`).then(setRun).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [id]);

  const submitReview = async (action) => {
    setError(""); setNotice(""); setBusy(true);
    try {
      const body = { action, rationale: review.rationale };
      if (action !== "request_reanalysis") body.final_decision = review.final_decision;
      const updated = await api(`/screenings/${id}/review`, { method: "POST", body });
      setRun(updated);
      setNotice(action === "request_reanalysis" ? "Re-analysis requested. The workflow is paused again for review." : "Human decision recorded and final report generated.");
      setReview((r) => ({ ...r, rationale: "" }));
      setTab(action === "request_reanalysis" ? "assessment" : "report");
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  useEffect(() => {
    if (tab !== "report") return;
    setReportError("");
    api(`/screenings/${id}/report`).then(setReport).catch((e) => setReportError(e.message));
  }, [tab, id, run?.status]);

  useEffect(() => {
    if (tab !== "resume" || !run?.resume_id) return;
    let objectUrl = "";
    setPdfError("");
    fetchBlob(`/resumes/${run.resume_id}/file`)
      .then((blob) => {
        objectUrl = URL.createObjectURL(blob);
        setPdfUrl(objectUrl);
      })
      .catch((e) => setPdfError(e.message));
    return () => { if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [tab, run?.resume_id]);

  const makeDraft = async () => {
    setOutreachMsg(""); setOutreachBusy(true);
    try {
      const data = await api(`/screenings/${id}/communication/draft`, {
        method: "POST",
        body: { recipient: outreach.recipient, note: outreach.note },
      });
      setDraft(data);
      setConfirmed(false);
    } catch (e) { setOutreachMsg(e.message); }
    finally { setOutreachBusy(false); }
  };

  const prepareEmail = async () => {
    if (!draft || !confirmed) return;
    setOutreachMsg(""); setOutreachBusy(true);
    try {
      const data = await api(`/screenings/${id}/communication/prepare`, {
        method: "POST",
        body: {
          recipient: draft.recipient,
          subject: draft.subject,
          body: draft.body,
          prepared_confirmed: true,
        },
      });
      setOutreachMsg("Prepared and recorded as NOT SENT. Your mail client should open — review and send it yourself.");
      window.location.href = data.mailto;
    } catch (e) { setOutreachMsg(e.message); }
    finally { setOutreachBusy(false); }
  };

  const evidenceBlocks = run?.retrieved_evidence || [];
  const citedIds = useMemo(() => {
    const map = {};
    (run?.assessments || []).forEach((a) => { map[a.criterion_id] = new Set(a.evidence_chunk_ids || []); });
    return map;
  }, [run]);

  if (!run) return <div className="panel empty">{error || "Loading screening run…"}</div>;

  const coverage = run.evidence_coverage || {};
  const rec = run.ai_recommendation || {};
  const flags = run.validation?.flags || [];
  const globalFlags = flags.filter((f) => f.criterion_id == null);

  const download = () => {
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `fairhire-report-${id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div>
      <div className="row small" style={{ marginBottom: 10 }}>
        <Link to={`/jobs/${run.job?.id}`}>← All candidates for {run.job?.title}</Link>
      </div>

      <header className="page-head">
        <div>
          <h1>{run.candidate_label || run.candidate_reference}</h1>
          <p>
            {run.candidate_reference} · {run.job?.title} · criteria v{run.criteria_version} ·{" "}
            {run.resume_filename} · {run.page_count} page(s)
          </p>
          <div style={{ marginTop: 8 }}><ProfileLinks links={run.links} /></div>
        </div>
        <div className="row">
          <StatusBadge value={run.status === "completed" ? "completed" : run.status} />
        </div>
      </header>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}

      <div className="summary-grid">
        <div className="panel tight">
          <div className="stat-label">Evidence coverage</div>
          <div className="coverage-value">{coverage.percentage == null ? "—" : `${coverage.percentage}%`}</div>
          <div className="muted small">Weighted evidence found, not a hiring probability.</div>
        </div>
        <div className="panel tight">
          <div className="stat-label">AI advisory</div>
          <div className="rec-code">{rec.code || "—"}</div>
          <div className="muted small">{rec.text || "No advisory text."}</div>
        </div>
        <div className="panel tight">
          <div className="stat-label">AI conclusion · advisory only</div>
          <div style={{ fontSize: 14.5, color: "var(--text-soft)", marginTop: 6 }}>
            {rec.model_conclusion || <span className="muted">No model conclusion was returned for this run.</span>}
          </div>
        </div>
        <div className="panel tight">
          <div className="stat-label">Responsible-AI validation</div>
          <div className="coverage-value small-value">{run.validation?.error_count || 0} errors · {run.validation?.warning_count || 0} warnings</div>
          <div className="muted small">{run.validation?.fatal ? "Manual review required" : "Validated before display"}</div>
        </div>
      </div>

      <div className="panel tight privacy-strip">
        <span><strong>Privacy:</strong> PII masked — {run.privacy?.pii?.entities_masked ?? 0} entities</span>
        <span>Protected categories removed — {Object.keys(run.privacy?.protected_attributes?.removed_categories || {}).join(", ") || "none"}</span>
        <span>Prompt-injection flags — {run.privacy?.injection_flags?.length || 0}</span>
        <span><strong>Model:</strong> {run.configuration.llm_provider} · {run.configuration.llm_model || "—"}</span>
        <span>Embeddings: {run.configuration.embedding_model} · top-{run.configuration.top_k}</span>
      </div>

      <div className="tabs">
        {tabs.map(([key, label]) => (
          <button key={key} className={`tab ${tab === key ? "active" : ""}`} onClick={() => setTab(key)}>{label}</button>
        ))}
      </div>

      {tab === "assessment" && (
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Criterion assessments</h2>
              <p className="muted small mb-0">
                Each status comes only from the cited resume chunks. Open “Why?” for the exact quote and source.
              </p>
            </div>
          </div>

          <div className="assessment-list">
            {run.assessments.map((a) => {
              const first = a.evidence?.[0];
              const flagCount = a.validation_flags?.length || 0;
              return (
                <article className={`assessment-card ${statusClass[a.status] || ""}`} key={a.id}>
                  <div className="assessment-head">
                    <div>
                      <h3>
                        {a.criterion_name} <span className={`tag ${a.criterion_type}`}>{a.criterion_type}</span>
                      </h3>
                      <div className="source-line">
                        <span>From: page {a.page_refs?.join(", ") || "—"}</span>
                        <span>·</span>
                        <span>{a.section_refs?.join(", ") || "no section"}</span>
                        <span>·</span>
                        <span>{a.evidence_chunk_ids?.join(", ") || "no cited chunk"}</span>
                        {first?.similarity != null && <span>· match {Math.round(first.similarity * 100)}%</span>}
                      </div>
                    </div>
                    <div className="right-stack">
                      <StatusBadge value={a.status} />
                      <Confidence value={a.confidence} />
                    </div>
                  </div>

                  <p className="assessment-explain">{a.explanation}</p>

                  {a.supporting_text && (
                    <details className="quote">
                      <summary>Why? See the exact quoted evidence</summary>
                      <blockquote>{a.supporting_text}</blockquote>
                      <div className="source-line">
                        Source: resume page {a.page_refs?.join(", ") || "—"} · section {a.section_refs?.join(", ") || "—"} · chunk {a.evidence_chunk_ids?.join(", ")}
                      </div>
                    </details>
                  )}

                  {a.missing_or_uncertain && a.status !== "Not Evidenced" && (
                    <div className="muted small" style={{ marginTop: 6 }}>
                      Partial or uncertain evidence — recruiter attention recommended. This is not a negative claim.
                    </div>
                  )}
                  {a.status === "Not Evidenced" && (
                    <div className="muted small" style={{ marginTop: 6 }}>
                      No supporting evidence was retrieved. Recorded as “Not Evidenced”, not as a negative claim about the candidate.
                    </div>
                  )}

                  {!!flagCount && (
                    <details className="reviewer-note">
                      <summary>{flagCount} validation note{flagCount === 1 ? "" : "s"}</summary>
                      <ul className="flag-list">
                        {a.validation_flags.map((f, i) => (
                          <li key={i} className={f.severity}>{f.type}: {f.message}</li>
                        ))}
                      </ul>
                    </details>
                  )}
                </article>
              );
            })}
          </div>

          {!!coverage.contributions?.length && (
            <div className="coverage-block">
              <h3>How coverage was calculated</h3>
              <p className="muted small">{coverage.formula}</p>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Criterion</th><th>Type</th><th>Status</th><th>Weight</th><th>Contribution</th></tr></thead>
                  <tbody>
                    {coverage.contributions.map((c) => (
                      <tr key={c.criterion_id}>
                        <td>{c.criterion}</td><td>{c.type}</td><td><StatusBadge value={c.status} /></td>
                        <td>{c.weight}</td><td>{c.weighted_contribution}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="muted small">{coverage.disclaimer}</p>
            </div>
          )}

          {!!flags.length && (
            <details className="coverage-block" style={{ marginTop: 18 }}>
              <summary style={{ cursor: "pointer", fontWeight: 650 }}>All validation flags ({flags.length})</summary>
              <ul className="flag-list">
                {flags.map((f, i) => <li key={i} className={f.severity}>{f.type}: {f.message}</li>)}
              </ul>
            </details>
          )}
        </section>
      )}

      {tab === "evidence" && (
        <section className="panel">
          <h2>Evidence &amp; source</h2>
          <p className="muted">
            For every criterion the resume was searched and the top {run.configuration.top_k} chunks were kept.
            This is the exact source behind each status — chunk id, page, section and similarity.
          </p>
          {!evidenceBlocks.length && <div className="empty">No retrieval evidence is stored for this run.</div>}
          {evidenceBlocks.map((block) => (
            <details className="evidence-block" key={block.criterion_id} open>
              <summary>
                <strong>{block.criterion}</strong>
                <span className={`tag ${block.type}`}>{block.type}</span>
                <span className="muted small">query: “{block.query}”</span>
              </summary>
              <div className="evidence-hits">
                {block.evidence.map((hit) => (
                  <article className="hit" key={hit.chunk_uid}>
                    <div className="row space-between">
                      <span className="chunk-id">
                        {hit.chunk_uid}
                        {citedIds[block.criterion_id]?.has(hit.chunk_uid) && (
                          <span className="badge green" style={{ marginLeft: 8 }}>cited in assessment</span>
                        )}
                      </span>
                      <span className="muted small">page {hit.page} · {hit.section} · similarity {hit.similarity}</span>
                    </div>
                    <p className="hit-text">{hit.text}</p>
                  </article>
                ))}
                {!block.evidence.length && <div className="empty">No chunks retrieved for this criterion.</div>}
              </div>
            </details>
          ))}
        </section>
      )}

      {tab === "resume" && (
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Original resume</h2>
              <p className="muted small mb-0">
                Served through the authenticated API. The browser never gets an unauthenticated file URL.
              </p>
            </div>
            {pdfUrl && (
              <a className="btn ghost small" href={pdfUrl} download={run.resume_filename}>Download PDF</a>
            )}
          </div>
          {pdfError && <div className="alert warn">{pdfError}</div>}
          {!pdfUrl && !pdfError && <div className="empty">Loading the PDF…</div>}
          {pdfUrl && (
            <iframe
              title="Resume PDF"
              src={pdfUrl}
              style={{ width: "100%", height: "72vh", border: "1px solid var(--line)", borderRadius: 10 }}
            />
          )}
        </section>
      )}

      {tab === "review" && (
        <section className="panel">
          <h2>Human review</h2>
          <div className="review-banner">
            <div>
              <div className="stat-label">AI advisory — decision support only</div>
              <strong>{rec.code}</strong>
              <p style={{ margin: "6px 0" }}>{rec.text}</p>
              {rec.model_conclusion && <p className="muted small">Model conclusion: {rec.model_conclusion}</p>}
              <p className="muted small mb-0">{rec.disclaimer}</p>
            </div>
            <StatusBadge value={run.status === "completed" ? "completed" : run.status} />
          </div>

          {run.human_decision ? (
            <div className="decision-box">
              <h3>Final human decision: <StatusBadge value={run.human_decision.final_decision} /></h3>
              {run.human_decision.is_override && <div className="override-chip">Recruiter override · original advisory preserved</div>}
              <dl className="facts">
                <div><dt>Decision basis</dt><dd>{run.human_decision.action}</dd></div>
                <div><dt>Original AI advisory</dt><dd>{run.human_decision.original_recommendation}</dd></div>
                <div><dt>Recorded by</dt><dd>user #{run.human_decision.reviewer_id}</dd></div>
                <div><dt>Recorded</dt><dd>{run.human_decision.created_at ? new Date(run.human_decision.created_at).toLocaleString() : "—"}</dd></div>
              </dl>
              <blockquote>{run.human_decision.rationale}</blockquote>
            </div>
          ) : run.status !== "awaiting_review" ? (
            <div className="empty">This run is not awaiting a human decision (status: {run.status}).</div>
          ) : user?.role !== "recruiter" ? (
            <div className="empty">
              Only the recruiter records the final decision. You are signed in as{" "}
              {user?.role?.replace("_", " ")}. You can still inspect every cited source.
            </div>
          ) : (
            <div className="stack review-form">
              <div className="grid-2">
                <label>Decision basis
                  <select value={review.action} onChange={(e) => setReview({ ...review, action: e.target.value })}>
                    <option value="accept">Accept the AI advisory</option>
                    <option value="override">Override the AI advisory</option>
                  </select>
                </label>
                <label>Final decision
                  <select value={review.final_decision} onChange={(e) => setReview({ ...review, final_decision: e.target.value })}>
                    <option value="shortlist">Shortlist</option>
                    <option value="interview">Interview</option>
                    <option value="hold">On hold</option>
                    <option value="reject">Reject</option>
                  </select>
                </label>
              </div>
              <label>Mandatory rationale
                <textarea
                  rows={4}
                  value={review.rationale}
                  onChange={(e) => setReview({ ...review, rationale: e.target.value })}
                  placeholder="Which cited evidence did you inspect? Why is this the right decision?"
                />
              </label>
              {review.action === "override" && (
                <div className="alert warn">
                  You are overriding the AI advisory. The original advisory is preserved and the override
                  is visible in the report and audit trail.
                </div>
              )}
              <div className="row">
                <button className="btn" disabled={busy || !review.rationale.trim()} onClick={() => submitReview(review.action)}>
                  Record final decision
                </button>
                <button className="btn ghost" disabled={busy || !review.rationale.trim() || run.reanalysis_count >= 2} onClick={() => submitReview("request_reanalysis")}>
                  Request re-analysis ({run.reanalysis_count}/2)
                </button>
              </div>
              <p className="muted small mb-0">
                The workflow is paused by a real LangGraph interrupt and persisted in SQLite. Your identity
                comes from the validated token, not from this form. No report exists until you decide.
              </p>
            </div>
          )}
        </section>
      )}

      {tab === "report" && (
        <section className="panel">
          <div className="panel-head">
            <h2>Final report</h2>
            {report && (
              <div className="report-actions">
                <button className="btn ghost small" onClick={() => window.print()}>Print / save PDF</button>
                <button className="btn ghost small" onClick={download}>Download JSON</button>
              </div>
            )}
          </div>
          {reportError && <div className="alert warn">{reportError}</div>}
          {!report && !reportError && <div className="empty">Loading report…</div>}
          {report && (
            <div className="report">
              <div className="report-head">
                <div><span className="stat-label">Candidate</span><strong>{run.candidate_label || report.candidate_reference}</strong></div>
                <div><span className="stat-label">Job</span><strong>{report.job?.title}</strong></div>
                <div><span className="stat-label">Criteria version</span><strong>v{report.criteria_version}</strong></div>
                <div><span className="stat-label">Coverage</span><strong>{report.evidence_coverage?.percentage}%</strong></div>
                <div><span className="stat-label">Final decision</span><strong><StatusBadge value={report.human_decision.final_decision} /></strong></div>
              </div>

              <div className="decision-box">
                <h3>Decision record</h3>
                {report.override && <div className="override-chip">Recruiter override · original AI advisory preserved</div>}
                <p><strong>Rationale:</strong> {report.human_decision.rationale}</p>
                <p className="muted small">
                  Recorded by: {report.reviewer?.name} ({report.reviewer?.role}) ·{" "}
                  {new Date(report.human_decision.recorded_at).toLocaleString()}
                </p>
                <p className="muted small mb-0">
                  Original AI advisory: {report.ai_recommendation?.code} — {report.ai_recommendation?.text}
                </p>
              </div>

              <div className="decision-box">
                <h3>Post-decision candidate e-mail</h3>
                {user?.role !== "recruiter" ? (
                  <p className="muted small mb-0">
                    Only the recruiter prepares and sends candidate communication. You can still read
                    the full decision record above.
                  </p>
                ) : (
                  <>
                <p className="muted small">
                  FairHire AI prepares the text; it never sends e-mail. You review the message, confirm,
                  and send it from your own mail client. The audit trail records “prepared, not sent”.
                </p>
                <div className="grid-2">
                  <label>Recipient e-mail
                    <input
                      type="email"
                      value={outreach.recipient}
                      onChange={(e) => { setOutreach({ ...outreach, recipient: e.target.value }); setDraft(null); }}
                      placeholder="candidate@example.com"
                    />
                  </label>
                  <label>Optional personal note
                    <input
                      value={outreach.note}
                      onChange={(e) => { setOutreach({ ...outreach, note: e.target.value }); setDraft(null); }}
                      placeholder="Add one sentence if useful"
                    />
                  </label>
                </div>
                <div className="row" style={{ marginTop: 10 }}>
                  <button className="btn ghost small" disabled={outreachBusy || outreach.recipient.length < 3}
                          onClick={makeDraft}>
                    {outreachBusy ? "Working…" : "Prepare draft"}
                  </button>
                </div>
                {outreachMsg && <div className="alert info" style={{ marginTop: 10 }}>{outreachMsg}</div>}
                {draft && (
                  <div className="stack" style={{ marginTop: 12 }}>
                    <label>Subject
                      <input value={draft.subject}
                             onChange={(e) => setDraft({ ...draft, subject: e.target.value })} />
                    </label>
                    <label>Message
                      <textarea rows={10} value={draft.body}
                                onChange={(e) => setDraft({ ...draft, body: e.target.value })} />
                    </label>
                    <label className="row" style={{ gap: 8, alignItems: "flex-start" }}>
                      <input type="checkbox" checked={confirmed}
                             onChange={(e) => setConfirmed(e.target.checked)} />
                      <span>I have reviewed this message and confirm it may be prepared for sending.</span>
                    </label>
                    <button className="btn" disabled={!confirmed || outreachBusy}
                            onClick={prepareEmail}>
                      Open mail client · record as prepared, not sent
                    </button>
                  </div>
                )}
                  </>
                )}
              </div>

              <h3>Evidence behind each criterion</h3>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Criterion</th><th>Status</th><th>Source</th><th>Quoted evidence</th><th>Explanation</th></tr></thead>
                  <tbody>
                    {report.assessments.map((a) => {
                      const live = run.assessments.find((x) => x.criterion_id === a.criterion_id);
                      return (
                        <tr key={a.criterion_id}>
                          <td>{live?.criterion_name || `Criterion ${a.criterion_id}`}</td>
                          <td><StatusBadge value={a.status} /></td>
                          <td className="small">
                            p.{a.page_refs?.join(", ") || "—"}<br />
                            <span className="muted">{a.evidence_chunk_ids?.join(", ") || "no chunk"}</span>
                          </td>
                          <td className="small">{a.supporting_text || <span className="muted">No supporting quote</span>}</td>
                          <td className="small">{a.explanation}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <details className="coverage-block">
                <summary style={{ cursor: "pointer", fontWeight: 650 }}>Evidence trace (retrieval queries and chunks)</summary>
                {report.retrieved_evidence?.map((block) => (
                  <div key={block.criterion_id} style={{ marginTop: 12 }}>
                    <strong>{block.criterion}</strong> <span className="muted small">query: “{block.query}”</span>
                    <ul className="small">
                      {block.evidence.map((h) => (
                        <li key={h.chunk_uid}>
                          <span className="chunk-id">{h.chunk_uid}</span> · page {h.page} · {h.section} · similarity {h.similarity}
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </details>

              <div className="coverage-block">
                <h3>Audit timeline</h3>
                <ol className="timeline">
                  {(report.audit_timeline || []).map((e, i) => (
                    <li key={i}>
                      <span className="muted small">{e.at ? new Date(e.at).toLocaleString() : ""}</span>{" "}
                      <strong>{e.action}</strong> <span className="muted small">({e.actor_role})</span>
                    </li>
                  ))}
                </ol>
              </div>

              <details className="coverage-block">
                <summary style={{ cursor: "pointer", fontWeight: 650 }}>Run configuration</summary>
                <pre>{JSON.stringify(report.configuration, null, 2)}</pre>
              </details>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
