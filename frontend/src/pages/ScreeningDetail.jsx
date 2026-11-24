import React, { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";

const tabs = [
  ["assessment", "Assessment"],
  ["evidence", "Evidence Explorer"],
  ["review", "Human Review"],
  ["report", "Final Report"],
];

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

  if (!run) return <div className="panel empty">{error || "Loading screening run…"}</div>;

  const coverage = run.evidence_coverage || {};
  const rec = run.ai_recommendation || {};
  const flags = run.validation?.flags || [];

  const download = () => {
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `recruitlens-report-${id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>{run.candidate_reference} <span className="muted">· screening #{run.id}</span></h1>
          <p className="muted">{run.job?.title} · criteria v{run.criteria_version} · resume {run.resume_filename} · {run.page_count} page(s)</p>
        </div>
        <StatusBadge value={run.status} />
      </header>
      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}

      <div className="summary-grid">
        <div className="panel tight">
          <div className="stat-label">Evidence Coverage</div>
          <div className="coverage-value">{coverage.percentage == null ? "—" : `${coverage.percentage}%`}</div>
          <div className="muted small">Weighted coverage, not a hiring probability.</div>
        </div>
        <div className="panel tight">
          <div className="stat-label">AI recommendation</div>
          <div className="rec-code">{rec.code || "—"}</div>
          <div className="muted small">{rec.text}</div>
        </div>
        <div className="panel tight">
          <div className="stat-label">Responsible-AI validation</div>
          <div className="coverage-value small-value">{run.validation?.error_count || 0} errors · {run.validation?.warning_count || 0} warnings</div>
          <div className="muted small">{run.validation?.fatal ? "Manual review required" : "Validated before display"}</div>
        </div>
        <div className="panel tight">
          <div className="stat-label">Model configuration</div>
          <div className="muted small">
            provider: <strong>{run.configuration.llm_provider || "—"}</strong><br />
            model: {run.configuration.llm_model || "—"}<br />
            embeddings: {run.configuration.embedding_model}<br />
            prompt: {run.configuration.prompt_version} · top-k {run.configuration.top_k}
          </div>
        </div>
      </div>

      {!!run.privacy && (
        <div className="panel tight privacy-strip">
          <span><strong>Privacy:</strong> PII masked — {run.privacy.pii?.entities_masked ?? 0} entities ({run.privacy.pii?.status})</span>
          <span>Protected categories removed — {Object.keys(run.privacy.protected_attributes?.removed_categories || {}).join(", ") || "none"}</span>
          <span>Prompt-injection flags — {run.privacy.injection_flags?.length || 0}</span>
        </div>
      )}

      <div className="tabs">
        {tabs.map(([key, label]) => (
          <button key={key} className={`tab ${tab === key ? "active" : ""}`} onClick={() => setTab(key)}>{label}</button>
        ))}
      </div>

      {tab === "assessment" && (
        <section className="panel">
          <div className="row space-between">
            <h2>Criterion assessments</h2>
            <span className="muted small">Statuses are generated only from retrieved resume evidence.</span>
          </div>
          <div className="assessment-list">
            {run.assessments.map((a) => (
              <article className="assessment-card" key={a.id}>
                <div className="row space-between">
                  <div>
                    <h3>{a.criterion_name} <span className={`tag ${a.criterion_type}`}>{a.criterion_type}</span></h3>
                    <div className="muted small">
                      {a.evidence_chunk_ids.join(", ") || "No cited chunk"} · pages {a.page_refs.join(", ") || "—"} · sections {a.section_refs.join(", ") || "—"}
                    </div>
                  </div>
                  <div className="right-stack">
                    <StatusBadge value={a.status} />
                    <Confidence value={a.confidence} />
                  </div>
                </div>
                {a.supporting_text && <blockquote>{a.supporting_text}</blockquote>}
                <p>{a.explanation}</p>
                {a.missing_or_uncertain && <div className="muted small">Missing or uncertain evidence — not a negative claim about the candidate.</div>}
                {!!a.validation_flags?.length && (
                  <ul className="flag-list">
                    {a.validation_flags.map((f, i) => <li key={i} className={f.severity}>{f.type}: {f.message}</li>)}
                  </ul>
                )}
              </article>
            ))}
          </div>

          {!!coverage.contributions?.length && (
            <div className="coverage-block">
              <h3>Transparent coverage</h3>
              <p className="muted small">{coverage.formula}</p>
              <table>
                <thead><tr><th>Criterion</th><th>Type</th><th>Status</th><th>Weight</th><th>Contribution</th></tr></thead>
                <tbody>
                  {coverage.contributions.map((c) => (
                    <tr key={c.criterion_id}>
                      <td>{c.criterion}</td><td>{c.type}</td><td>{c.status}</td>
                      <td>{c.weight}</td><td>{c.weighted_contribution}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="muted small">{coverage.disclaimer}</p>
            </div>
          )}

          {!!flags.length && (
            <div className="coverage-block">
              <h3>Validation flags</h3>
              <ul className="flag-list">
                {flags.map((f, i) => <li key={i} className={f.severity}>{f.type}: {f.message}</li>)}
              </ul>
            </div>
          )}
        </section>
      )}

      {tab === "evidence" && (
        <section className="panel">
          <h2>Evidence Explorer</h2>
          <p className="muted">Top-3 retrieved chunks per criterion, with the retrieval query, chunk id, similarity and page. Supporting text is quoted exactly; nothing is fabricated.</p>
          {(run.retrieved_evidence || []).map((block) => (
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
                      <span className="chunk-id">{hit.chunk_uid}</span>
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

      {tab === "review" && (
        <section className="panel">
          <h2>Human review</h2>
          <div className="review-banner">
            <div>
              <div className="stat-label">AI recommendation — decision support only</div>
              <strong>{rec.code}</strong>
              <p>{rec.text}</p>
              <p className="muted small">{rec.disclaimer}</p>
            </div>
            <StatusBadge value={run.status} />
          </div>

          {run.human_decision ? (
            <div className="decision-box">
              <h3>Final human decision: {run.human_decision.final_decision}</h3>
              {run.human_decision.is_override && <div className="override-chip">Reviewer override</div>}
              <dl className="facts">
                <div><dt>Action</dt><dd>{run.human_decision.action}</dd></div>
                <div><dt>Original AI recommendation</dt><dd>{run.human_decision.original_recommendation}</dd></div>
                <div><dt>Reviewer</dt><dd>user #{run.human_decision.reviewer_id}</dd></div>
                <div><dt>Recorded</dt><dd>{run.human_decision.created_at ? new Date(run.human_decision.created_at).toLocaleString() : "—"}</dd></div>
              </dl>
              <blockquote>{run.human_decision.rationale}</blockquote>
            </div>
          ) : run.status !== "awaiting_review" ? (
            <div className="empty">This run is not awaiting a human decision (status: {run.status}).</div>
          ) : user?.role !== "reviewer" ? (
            <div className="empty">Only an authorised reviewer can record the final decision. You are signed in as {user?.role}.</div>
          ) : (
            <div className="stack review-form">
              <div className="grid-2">
                <label>Action
                  <select value={review.action} onChange={(e) => setReview({ ...review, action: e.target.value })}>
                    <option value="accept">Accept recommendation</option>
                    <option value="override">Override recommendation</option>
                  </select>
                </label>
                <label>Final decision
                  <select value={review.final_decision} onChange={(e) => setReview({ ...review, final_decision: e.target.value })} disabled={review.action === "request_reanalysis"}>
                    <option value="shortlist">Shortlist</option>
                    <option value="interview">Interview</option>
                    <option value="reject">Reject</option>
                  </select>
                </label>
              </div>
              <label>Mandatory rationale
                <textarea rows={4} value={review.rationale} onChange={(e) => setReview({ ...review, rationale: e.target.value })} placeholder="Explain which evidence you inspected and why you reached this decision." />
              </label>
              {review.action === "override" && <div className="alert warn">You are overriding the AI recommendation. The original recommendation is preserved and the override is visible in the report.</div>}
              <div className="row">
                <button className="btn" disabled={busy || !review.rationale.trim()} onClick={() => submitReview(review.action)}>
                  Record final decision
                </button>
                <button className="btn ghost" disabled={busy || !review.rationale.trim() || run.reanalysis_count >= 2} onClick={() => submitReview("request_reanalysis")}>
                  Request re-analysis ({run.reanalysis_count}/2)
                </button>
              </div>
              <p className="muted small">The workflow is paused by a real LangGraph interrupt and persists in SQLite. Your identity comes from the validated token, not from this form.</p>
            </div>
          )}
        </section>
      )}

      {tab === "report" && (
        <section className="panel">
          <div className="row space-between">
            <h2>Final report</h2>
            {report && <button className="btn ghost small" onClick={download}>Download JSON</button>}
          </div>
          {reportError && <div className="alert warn">{reportError}</div>}
          {!report && !reportError && <div className="empty">Loading report…</div>}
          {report && (
            <div className="report">
              <div className="report-head">
                <div><span className="stat-label">Candidate</span><strong>{report.candidate_reference}</strong></div>
                <div><span className="stat-label">Job</span><strong>{report.job?.title}</strong></div>
                <div><span className="stat-label">Criteria version</span><strong>v{report.criteria_version}</strong></div>
                <div><span className="stat-label">Coverage</span><strong>{report.evidence_coverage?.percentage}%</strong></div>
              </div>
              <div className="decision-box">
                <h3>Human decision: {report.human_decision.final_decision}</h3>
                {report.override && <div className="override-chip">Reviewer override · original recommendation preserved</div>}
                <p><strong>Rationale:</strong> {report.human_decision.rationale}</p>
                <p className="muted small">Reviewer: {report.reviewer?.name} ({report.reviewer?.role}) · {new Date(report.human_decision.recorded_at).toLocaleString()}</p>
                <p className="muted small">Original AI recommendation: {report.ai_recommendation?.code} — {report.ai_recommendation?.text}</p>
              </div>
              <h3>Criterion results</h3>
              <table>
                <thead><tr><th>Criterion</th><th>Status</th><th>Evidence</th><th>Confidence</th><th>Explanation</th></tr></thead>
                <tbody>
                  {report.assessments.map((a) => (
                    <tr key={a.criterion_id}>
                      <td>{a.criterion_id}</td><td>{a.status}</td>
                      <td>{a.evidence_chunk_ids.join(", ") || "—"}</td>
                      <td>{Math.round((a.confidence || 0) * 100)}%</td>
                      <td>{a.explanation}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <h3>Configuration</h3>
              <pre>{JSON.stringify(report.configuration, null, 2)}</pre>
              <h3>Audit timeline</h3>
              <ol className="timeline">
                {(report.audit_timeline || []).map((e, i) => (
                  <li key={i}><span className="muted small">{e.at ? new Date(e.at).toLocaleString() : ""}</span> <strong>{e.action}</strong> <span className="muted small">({e.actor_role})</span></li>
                ))}
              </ol>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
