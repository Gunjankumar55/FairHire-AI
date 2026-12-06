import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, fetchBlob } from "../api.js";
import ActionCard from "../components/ActionCard.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import ProfileLinks from "../components/ProfileLinks.jsx";
import { hasHighlightMatch, highlightSegments } from "../utils/highlight.js";
import { canCommunicateCandidates, canDeleteCandidates, canRecordDecision, canRecruit, hasRole, rolesFor } from "../utils/access.js";
import { DECISION_REASONS, decisionRationale } from "../utils/decisionReasons.js";
import { candidateReference, formatIST } from "../utils/formatDate.js";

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

const STOP = new Set(["the","and","for","with","development","developer","programming","experience","skills","skill","knowledge","ability","using","use","used","work","role","required","good","build","design","implement","implemented","implementing","application","applications","service","services","system","systems","engineer","engineering","tool","tools","from","that","this","have","has","into","years","year"]);
function termsFor(criterionName = "", description = "") {
  const raw = `${criterionName} ${description}`.toLowerCase().match(/[a-z0-9+#]+/g) || [];
  return [...new Set(raw.filter((t) => t.length > 2 && !STOP.has(t)))];
}
function Highlight({ text = "", terms = [] }) {
  if (!text) return null;
  return (
    <>
      {highlightSegments(text, terms).map((segment, index) =>
        segment.highlighted
          ? <mark key={index} className="evidence-hit">{segment.text}</mark>
          : <React.Fragment key={index}>{segment.text}</React.Fragment>
      )}
    </>
  );
}

function KeywordMatchStatus({ text = "", terms = [] }) {
  const exactMatch = hasHighlightMatch(text, terms);
  const label = !terms.length
    ? "No searchable criterion terms"
    : exactMatch
      ? "Criterion term found"
      : "No exact keyword match";
  return <span className={`badge ${exactMatch ? "green" : "slate"}`}>{label}</span>;
}

function Confidence({ value }) {
  const pct = Math.round((value || 0) * 100);
  const tone = pct >= 70 ? "green" : pct >= 50 ? "amber" : "red";
  return <span className={`confidence ${tone}`}>{pct}% confidence</span>;
}

export default function ScreeningDetail({ user }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const requestedTab = searchParams.get("tab");
  const [run, setRun] = useState(null);
  const [tab, setTab] = useState(() => tabs.some(([key]) => key === requestedTab) ? requestedTab : "assessment");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [report, setReport] = useState(null);
  const [reportError, setReportError] = useState("");
  const [review, setReview] = useState({
    final_decision: "interview",
    reason: DECISION_REASONS[0],
    notes: "",
  });
  const [busy, setBusy] = useState(false);
  const [pdfUrl, setPdfUrl] = useState("");
  const [pdfError, setPdfError] = useState("");
  const [profileLinks, setProfileLinks] = useState({ github: "", leetcode: "", portfolio: "", linkedin: "" });
  const [profileLinksBusy, setProfileLinksBusy] = useState(false);
  const [outreach, setOutreach] = useState({ recipient: "", note: "" });
  const [draft, setDraft] = useState(null);
  const [outreachMsg, setOutreachMsg] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [outreachBusy, setOutreachBusy] = useState(false);
  const [actionCard, setActionCard] = useState(null);
  const [postDecisionPrompt, setPostDecisionPrompt] = useState(null);
  const [decisionEdit, setDecisionEdit] = useState(null);
  const [decisionEditBusy, setDecisionEditBusy] = useState(false);
  const [outbox, setOutbox] = useState([]);
  const [progress, setProgress] = useState(null);

  const load = () => api(`/screenings/${id}`).then((data) => {
    setRun(data);
    setOutreach((current) => ({
      ...current,
      recipient: current.recipient || data.candidate_email || "",
    }));
    setProfileLinks(Object.fromEntries(
      ["github", "leetcode", "portfolio", "linkedin"].map((type) => [
        type,
        data.links?.find((link) => link.type === type && link.supplied_by === "recruiter")?.url || "",
      ]),
    ));
  }).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [id]);

  useEffect(() => {
    api(`/screenings/${id}/outbox`)
      .then(setOutbox)
      .catch(() => setOutbox([]));
  }, [id, run?.status, actionCard]);

  useEffect(() => {
    let active = true;
    let timer = null;
    const fetchProgress = () => api(`/screenings/${id}/progress`)
      .then((data) => {
        if (!active) return;
        setProgress(data);
        const settled = data.paused || ["completed", "failed"].includes(data.status);
        if (settled && timer) { clearInterval(timer); timer = null; }
        if (!settled) load();
      })
      .catch(() => { if (active) setProgress(null); });

    fetchProgress();
    timer = setInterval(fetchProgress, 4000);
    return () => { active = false; if (timer) clearInterval(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, run?.status]);

  const reviewRationale = decisionRationale(review.reason, review.notes);

  const removeCandidate = async () => {
    if (!run) return;
    const name = run.candidate_label || run.candidate_reference;
    if (!window.confirm(`Delete ${name} from this job?\n\nThis removes the screening run, decision and HR records for this application. The resume stays in the candidate library.`)) return;
    setError(""); setNotice(""); setBusy(true);
    try {
      await api(`/screenings/${id}`, { method: "DELETE" });
      navigate(run.job?.id ? `/jobs/${run.job.id}` : "/screening");
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  const markSelected = async () => {
    if (!run) return;
    const name = run.candidate_label || run.candidate_reference;
    if (!window.confirm(`Mark ${name} as selected?\n\nThis records the final "selected" decision and prepares the offer hand-off. The original AI advisory stays unchanged.`)) return;
    setError(""); setNotice(""); setBusy(true);
    try {
      const result = await api(`/screenings/${id}/board-move`, {
        method: "POST",
        body: {
          column: "offer",
          rationale: `Recruiter marked ${name} as selected after the interview stage.`,
        },
      });
      setRun(result.screening);
      setNotice("Candidate marked as selected. The offer hand-off is ready.");
      setPostDecisionPrompt({
        screeningId: id,
        candidate: name,
        recipient: result.screening?.candidate_email || run.candidate_email || "",
        decision: "selected",
      });
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  const submitReview = async (action) => {
    setError(""); setNotice(""); setBusy(true);
    try {
      const body = { rationale: reviewRationale };
      if (action === "request_reanalysis") {
        body.action = "request_reanalysis";
        body.rationale = reviewRationale || "Re-analysis requested by the reviewer.";
      } else {
        body.final_decision = review.final_decision;
      }
      const updated = await api(`/screenings/${id}/review`, { method: "POST", body });
      setRun(updated);
      setNotice(action === "request_reanalysis" ? "Re-analysis requested. The workflow is paused again for review." : "");
      setReview((r) => ({ ...r, notes: "" }));
      setTab(action === "request_reanalysis" ? "assessment" : "report");
      if (action !== "request_reanalysis") {
        setActionCard(null);
        setPostDecisionPrompt({
          screeningId: id,
          candidate: updated.candidate_label || updated.candidate_reference,
          recipient: updated.candidate_email || "",
          decision: updated.human_decision?.final_decision,
        });
      }
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  const saveEditedDecision = async () => {
    if (!decisionEdit) return;
    setError(""); setNotice(""); setDecisionEditBusy(true);
    try {
      const updated = await api(`/screenings/${id}/decision`, {
        method: "PUT",
        body: decisionEdit,
      });
      setRun(updated);
      setDecisionEdit(null);
      setNotice("Final decision updated. The original AI advisory remains unchanged.");
    } catch (e) {
      setError(e.message);
    } finally {
      setDecisionEditBusy(false);
    }
  };

  const handoffDecisionToHr = async () => {
    if (!postDecisionPrompt) return;
    const kind = {
      interview: "schedule_interview",
      shortlist: "contact_candidate",
      selected: "send_offer",
      reject: "contact_candidate",
      hold: "contact_candidate",
    }[postDecisionPrompt.decision] || "other";
    setError(""); setNotice(""); setBusy(true);
    try {
      await api(`/screenings/${id}/delegate-to-hr`, {
        method: "POST",
        body: {
          kind,
          message: `Please follow up with ${postDecisionPrompt.candidate} after the ${postDecisionPrompt.decision} decision.`,
          priority: ["interview", "selected"].includes(postDecisionPrompt.decision) ? "high" : "normal",
        },
      });
      setPostDecisionPrompt(null);
      setNotice("Candidate handed to HR Operations.");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (tab !== "report") return;
    setReportError("");
    api(`/screenings/${id}/report`).then(setReport).catch((e) => setReportError(e.message));
  }, [tab, id, run?.status, run?.human_decision?.final_decision, run?.human_decision?.rationale]);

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

  const sendCandidateEmail = async () => {
    if (!draft || !confirmed) return;
    setOutreachMsg(""); setOutreachBusy(true);
    try {
      const result = await api(`/screenings/${id}/communication/send`, {
        method: "POST",
        body: {
          recipient: draft.recipient,
          subject: draft.subject,
          body: draft.body,
          confirmed: true,
        },
      });
      setOutbox((current) => [result.message, ...current]);
      setOutreachMsg(
        result.delivery_mode === "smtp"
          ? "Email sent through SMTP and recorded in the delivery history."
          : "No email was sent because SMTP is not configured. The draft was recorded as simulated.",
      );
      setConfirmed(false);
    } catch (e) { setOutreachMsg(e.message); }
    finally { setOutreachBusy(false); }
  };

  const saveProfileLinks = async (event) => {
    event.preventDefault();
    if (!run?.resume_id) return;
    setError(""); setNotice(""); setProfileLinksBusy(true);
    try {
      const links = Object.entries(profileLinks)
        .filter(([, url]) => url.trim())
        .map(([type, url]) => ({ type, url: url.trim() }));
      const updatedResume = await api(`/resumes/${run.resume_id}/links`, { method: "PUT", body: { links } });
      setRun((current) => current ? { ...current, links: updatedResume.links } : current);
      setNotice("Profile links saved for manual verification only; they are not used in screening.");
    } catch (e) { setError(e.message); }
    finally { setProfileLinksBusy(false); }
  };

  const evidenceBlocks = run?.retrieved_evidence || [];
  const runCriteria = run?.criteria_snapshot?.length ? run.criteria_snapshot : (run?.job?.criteria || []);
  const criteriaById = useMemo(() => {
    const map = {};
    runCriteria.forEach((c) => { map[c.id] = c; });
    return map;
  }, [run]);
  const citedIds = useMemo(() => {
    const map = {};
    (run?.assessments || []).forEach((a) => { map[a.criterion_id] = new Set(a.evidence_chunk_ids || []); });
    return map;
  }, [run]);

  if (!run) return <div className="panel empty">{error || "Loading screening run…"}</div>;

  const coverage = run.evidence_coverage || {};
  const storedRecommendation = run.ai_recommendation;
  const hasRecommendation = Boolean(
    typeof storedRecommendation?.label === "string" &&
    storedRecommendation.label.trim() &&
    typeof storedRecommendation?.text === "string" &&
    storedRecommendation.text.trim() &&
    !["manual_review_required", "no_recommendation"].includes(storedRecommendation.code) &&
    !storedRecommendation.text.toLowerCase().includes("no recommendation")
  );
  const rec = hasRecommendation ? storedRecommendation : {
    label: "Cautious AI take - assessment incomplete",
    stance: "caution",
    text: "This assessment could not be completed, so there is no reliable positive or negative signal. Review the source resume before deciding.",
    model_conclusion: "",
  };
  const finalDecision = run.human_decision?.final_decision || null;
  const llmMetadata = run.llm_metadata || {};
  const isAdmin = hasRole(user, "system_admin");
  const candidateSummary = (run.candidate_summary || rec.model_conclusion || "").trim();
  const fallbackUsed = Boolean(llmMetadata.fallback_used);
  const fallbackFailed = !fallbackUsed && Boolean(llmMetadata.fallback_reason);
  const reviewable = ["awaiting_review", "manual_review"].includes(run.status);
  const missingMandatory = coverage.mandatory_not_evidenced || [];
  let reviewState;
  if (finalDecision) {
    reviewState = {
      title: `Decision recorded: ${finalDecision.replaceAll("_", " ")}`,
      detail: "The recruiter recorded the outcome. Review the report for the rationale and next steps.",
      tone: "decision-recorded",
    };
  } else if (["created", "processing"].includes(run.status)) {
    reviewState = {
      title: "Screening in progress",
      detail: "Evidence is still being prepared. Review the recommendation after the screening completes.",
      tone: "review-needed",
    };
  } else if (run.validation?.fatal) {
    reviewState = {
      title: "Manual review required",
      detail: "Assessment checks need attention. Verify the original resume before deciding.",
      tone: "review-needed",
    };
  } else if (missingMandatory.length) {
    reviewState = {
      title: `Decision needed · ${missingMandatory.length} mandatory evidence gap${missingMandatory.length === 1 ? "" : "s"}`,
      detail: `Check the source resume for: ${missingMandatory.join(", ")}. A resume gap is not proof the candidate lacks the skill.`,
      tone: "review-needed",
    };
  } else if (rec.stance === "caution") {
    reviewState = {
      title: "Decision needed · evidence needs checking",
      detail: "Review partial evidence and validation warnings, then record the human outcome.",
      tone: "review-needed",
    };
  } else {
    reviewState = {
      title: "Recruiter decision required",
      detail: "Check the cited evidence against the criteria, then record the human outcome.",
      tone: "review-needed",
    };
  }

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

      <header className="candidate-header panel">
        <div className="candidate-header-main">
          <div className="candidate-avatar">{(run.candidate_label || "C").slice(0, 1).toUpperCase()}</div>
          <div>
            <div className="eyebrow">{run.job?.title || "Job"} · Criteria v{run.criteria_version}</div>
            <h1 className="candidate-name-title">{run.candidate_label || run.candidate_reference}</h1>
            <div className="candidate-meta">
              <span>Reference {candidateReference(run.candidate_reference)}</span>
              <span>•</span>
              <span>{run.page_count} page{run.page_count === 1 ? "" : "s"}</span>
              <span>•</span>
              <span>Application <StatusBadge value={run.application_status} /></span>
            </div>
            <div style={{ marginTop: 10 }}><ProfileLinks links={run.links} /></div>
            {canRecruit(user) && (
              <details className="profile-link-editor">
                <summary>Missing a profile link? Add it manually</summary>
                <p className="muted small">Paste a public URL. These links are for manual verification and never affect screening.</p>
                <form onSubmit={saveProfileLinks}>
                  {[
                    ["github", "GitHub"],
                    ["leetcode", "LeetCode"],
                    ["portfolio", "Portfolio"],
                    ["linkedin", "LinkedIn"],
                  ].map(([type, label]) => (
                    <label className="profile-link-field" key={type}>
                      {label}
                      <input
                        type="url"
                        value={profileLinks[type]}
                        onChange={(event) => setProfileLinks((current) => ({ ...current, [type]: event.target.value }))}
                        placeholder={`https://${type === "portfolio" ? "example.com" : `${type}.com`}/...`}
                      />
                    </label>
                  ))}
                  <button className="btn btn-small" type="submit" disabled={profileLinksBusy}>
                    {profileLinksBusy ? "Saving..." : "Save profile links"}
                  </button>
                </form>
              </details>
            )}
          </div>
        </div>
        <div className="candidate-header-side">
          <div className="muted small">Review status</div>
          <StatusBadge value={run.status === "completed" ? (finalDecision || "completed") : run.status} />
          {finalDecision && <div className="muted small">Recorded by recruiter</div>}
          {canRecordDecision(user) && finalDecision === "interview" && (
            <button className="btn small" style={{ marginTop: 10 }} disabled={busy} onClick={markSelected}>
              {busy ? "Updating…" : "Mark selected"}
            </button>
          )}
          {canDeleteCandidates(user) && !["created", "processing"].includes(run.status) && (
            <button className="btn ghost small" style={{ marginTop: 10 }} disabled={busy} onClick={removeCandidate}>
              {busy ? "Deleting…" : "Delete candidate"}
            </button>
          )}
        </div>
      </header>

      {progress && (
        <section className={`panel screening-progress ${progress.paused ? "is-paused" : ""}`}>
          <div className="panel-head">
            <div>
              <h2>Screening progress</h2>
              <p className="muted small mb-0">{progress.message}</p>
            </div>
            <span className="pill">
              {progress.completed_steps} of {progress.total_steps} steps done
            </span>
          </div>
          <ol className="progress-steps">
            {progress.steps.map((step, index) => (
              <li key={step.key} className={`progress-step ${step.status}`}>
                <span className="progress-dot">
                  {step.status === "done" ? "✓" : step.status === "paused" ? "!" : index + 1}
                </span>
                <div>
                  <strong>{step.label}</strong>
                  <p>{step.description}</p>
                </div>
              </li>
            ))}
          </ol>
          {progress.paused && (
            <div className="alert warn" role="status">
              The screening is paused at <strong>{progress.steps.find((step) => step.status === "paused")?.label}</strong>.
              Nothing is finalised until the recruiter records a decision with a reason.
            </div>
          )}
        </section>
      )}

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}
      {postDecisionPrompt && (
        <section className="panel post-decision-prompt" aria-label="Candidate follow-up">
          <div className="post-decision-summary">
            <span className="post-decision-check" aria-hidden="true">✓</span>
            <div>
              <strong>Decision recorded</strong>
              <p className="muted small mb-0">
                {postDecisionPrompt.candidate} · {postDecisionPrompt.decision.replaceAll("_", " ")}
                {" "}— choose a follow-up or continue without one.
              </p>
            </div>
          </div>
          <div className="row post-decision-actions">
            <button className="btn small" disabled={busy} onClick={() => {
              setActionCard(postDecisionPrompt);
              setPostDecisionPrompt(null);
            }}>Prepare candidate email</button>
            {canRecordDecision(user) && (
              <button className="btn ghost small" disabled={busy} onClick={handoffDecisionToHr}>
                {busy ? "Handing to HR…" : "Hand to HR"}
              </button>
            )}
            <button className="btn ghost small" disabled={busy} onClick={() => setPostDecisionPrompt(null)}>
              Not now
            </button>
          </div>
        </section>
      )}
      {!!run.errors?.length && (
        <div className="alert error" role="alert">
          <strong>This screening needs a manual check.</strong>{" "}
          {isAdmin
            ? run.errors.map((item) => item.message || item.code).join(" · ")
            : "One step did not complete. Please review the resume evidence before recording a decision."}
        </div>
      )}

      <div className="summary-grid">
        <div className="panel tight">
          <div className="stat-label">Evidence coverage</div>
          <div className="coverage-value">{coverage.percentage == null ? "—" : `${coverage.percentage}%`}</div>
          <div className="muted small">Weighted evidence found across criteria.</div>
        </div>
        <div className="panel tight">
          <div className="stat-label">AI recommendation</div>
          <div className={`rec-code ${rec.stance || ""}`}>{rec.label || (rec.code ? rec.code.replaceAll("_", " ") : "-")}</div>
          <div className="muted small">{rec.text || "No advisory text available."}</div>
        </div>
        <div className={`panel tight review-status-panel ${reviewState.tone}`}>
          <div className="stat-label">Review status</div>
          <div className="coverage-value small-value">
            {reviewState.title}
          </div>
          <div className="muted small">{reviewState.detail}</div>
        </div>
      </div>

      <div className="ai-summary-panel" style={{ marginTop: 14 }}>
        <h3>Key candidate evidence</h3>
        {candidateSummary ? (
          <p className="ai-summary-text large">{candidateSummary}</p>
        ) : (
          <p className="muted" style={{ margin: 0 }}>
            No qualitative summary was returned for this run. The criterion assessments below still show
            exactly what was found and where.
          </p>
        )}
      </div>

      <div className="panel tight metadata-strip">
        {isAdmin && <div className="meta-item"><span className="meta-k">Privacy checks</span><span className="meta-v">{run.privacy?.pii?.entities_masked ?? 0} personal details masked</span></div>}
        {isAdmin && (
          <div className="meta-item">
            <span className="meta-k">Model used</span>
            <span className="meta-v">{llmMetadata.provider || run.configuration.llm_provider} · {llmMetadata.model || run.configuration.llm_model || "—"}</span>
          </div>
        )}
        {isAdmin && llmMetadata.primary_model && (
          <div className="meta-item">
            <span className="meta-k">Primary model</span>
            <span className="meta-v">{llmMetadata.primary_model}</span>
          </div>
        )}
        {isAdmin && (
          <div className="meta-item"><span className="meta-k">Retrieval</span><span className="meta-v">{run.configuration.embedding_model} · {run.configuration.retrieval_candidate_k} candidates → {run.configuration.top_k} selected</span></div>
        )}
        {fallbackUsed && (
          <div className="meta-item warn" title={llmMetadata.fallback_reason || ""}>
            <span className="meta-k">Assessment mode</span>
            <span className="meta-v">Deterministic evidence fallback used — live model unavailable</span>
          </div>
        )}
        {fallbackFailed && (
          <div className="meta-item warn" title={llmMetadata.fallback_reason || ""}>
            <span className="meta-k">Assessment mode</span>
            <span className="meta-v">Live model unavailable; deterministic fallback also failed — manual review required</span>
          </div>
        )}
      </div>

      <div className="tabs modern-tabs">
        {tabs.map(([key, label]) => (
          <button key={key} className={`tab ${tab === key ? "active" : ""}`} onClick={() => setTab(key)}>
            <span className="tab-dot" />{label}
          </button>
        ))}
      </div>

      {tab === "assessment" && (
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Criterion assessments</h2>
              <p className="muted small mb-0">
                Each status is based only on the resume text shown below. Open “See the resume evidence
                for this point” to read the exact quote and where it came from.
              </p>
            </div>
          </div>

          <div className="assessment-list">
            {run.assessments.map((a) => {
              const first = a.evidence?.[0];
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
                        {isAdmin && (
                          <>
                            <span>·</span>
                            <span>{a.evidence_chunk_ids?.join(", ") || "no cited chunk"}</span>
                          </>
                        )}
                        {first?.similarity != null && <span>· match {Math.round(first.similarity * 100)}%</span>}
                      </div>
                    </div>
                    <div className="right-stack">
                      <StatusBadge value={a.status} />
                      <Confidence value={a.confidence} />
                    </div>
                  </div>

                  <p className="assessment-explain">
                    <Highlight text={a.explanation} terms={termsFor(a.criterion_name, criteriaById[a.criterion_id]?.description || "")} />
                  </p>

                  {a.supporting_text && (
                    <details className="quote">
                      <summary>View resume evidence</summary>
                      <blockquote><Highlight text={a.supporting_text} terms={termsFor(a.criterion_name, criteriaById[a.criterion_id]?.description || "")} /></blockquote>
                      <div className="source-line">
                        Source: resume page {a.page_refs?.join(", ") || "—"} · section {a.section_refs?.join(", ") || "—"}
                        {isAdmin && ` · chunk ${a.evidence_chunk_ids?.join(", ") || "—"}`}
                      </div>
                    </details>
                  )}

                  {a.missing_or_uncertain && a.status !== "Not Evidenced" && (
                    <div className="muted small" style={{ marginTop: 6 }}>
                      Partial or uncertain evidence — recruiter attention recommended. This is not a negative claim.
                    </div>
                  )}
                  {a.contradictory_evidence && (
                    <div className="alert warn" style={{ marginTop: 8 }}>
                      Conflicting resume statements were flagged. Verify both cited passages before relying on this assessment.
                    </div>
                  )}
                  {a.status === "Not Evidenced" && (
                    <div className="muted small" style={{ marginTop: 6 }}>
                      No supporting evidence was retrieved. Recorded as “Not Evidenced”, not as a negative claim about the candidate.
                    </div>
                  )}
                </article>
              );
            })}
          </div>

          {!!coverage.contributions?.length && (
            <div className="coverage-block">
              <div className="summary-grid">
                <div className="stat-card">
                  <div className="stat-value">{coverage.percentage}%</div>
                  <div className="stat-label">Overall evidence coverage</div>
                </div>
                <div className="stat-card">
                  <div className="stat-value">{coverage.mandatory?.percentage == null ? "—" : `${coverage.mandatory.percentage}%`}</div>
                  <div className="stat-label">Mandatory coverage</div>
                  <div className="muted small">
                    {coverage.mandatory?.status_counts?.Evidenced || 0} evidenced ·{" "}
                    {coverage.mandatory?.status_counts?.["Partially Evidenced"] || 0} partial ·{" "}
                    {coverage.mandatory?.status_counts?.["Not Evidenced"] || 0} not evidenced
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-value">{coverage.preferred?.percentage == null ? "—" : `${coverage.preferred.percentage}%`}</div>
                  <div className="stat-label">Preferred coverage</div>
                  <div className="muted small">
                    {coverage.preferred?.status_counts?.Evidenced || 0} evidenced ·{" "}
                    {coverage.preferred?.status_counts?.["Partially Evidenced"] || 0} partial ·{" "}
                    {coverage.preferred?.status_counts?.["Not Evidenced"] || 0} not evidenced
                  </div>
                </div>
              </div>
              {!!coverage.mandatory?.not_evidenced?.length && (
                <p className="alert warn">
                  Mandatory evidence gaps: {coverage.mandatory.not_evidenced.join(", ")}.
                </p>
              )}
              {!!coverage.mandatory?.partial?.length && (
                <p className="alert warn">
                  Mandatory criteria with partial evidence: {coverage.mandatory.partial.join(", ")}.
                </p>
              )}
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

          <div className="coverage-block" style={{ marginTop: 18 }}>
            <h3>Why this conclusion</h3>
            <ul className="plain-reasons">
              {!coverage.mandatory?.not_evidenced?.length && !coverage.mandatory?.partial?.length && (
                <li>Every mandatory criterion has clear supporting evidence in the resume.</li>
              )}
              {!!coverage.mandatory?.not_evidenced?.length && (
                <li>
                  No supporting evidence was found for{" "}
                  <strong>{coverage.mandatory.not_evidenced.join(", ")}</strong>. This is a
                  missing-evidence finding, not a negative claim about the candidate.
                </li>
              )}
              {!!coverage.mandatory?.partial?.length && (
                <li>
                  Evidence is partial for <strong>{coverage.mandatory.partial.join(", ")}</strong>, so
                  a reviewer should read the quoted section before deciding.
                </li>
              )}
              {!!coverage.preferred?.not_evidenced?.length && (
                <li>
                  Preferred criteria without retrieved evidence:{" "}
                  {coverage.preferred.not_evidenced.join(", ")}. Preferred items do not block a role on
                  their own.
                </li>
              )}
              <li>
                The final decision belongs to the recruiter. The AI summary and coverage help organise
                the evidence; they do not choose a candidate.
              </li>
            </ul>
          </div>
        </section>
      )}

      {tab === "evidence" && (
        <section className="panel">
          <h2>Evidence &amp; source</h2>
          <p className="muted">
            Each criterion searches a wider candidate pool, then deduplicates and diversifies the final{" "}
            {run.configuration.top_k} chunks sent to the model. Additional retrieved passages are visible separately.
            Green highlights mark exact criterion terms. If a chunk has no exact keyword match, it may still have
            been selected by semantic relevance; that alone does not mean the candidate lacks the skill.
          </p>
          {!evidenceBlocks.length && <div className="empty">No retrieval evidence is stored for this run.</div>}
          {evidenceBlocks.map((block) => {
            const terms = termsFor(block.criterion, criteriaById[block.criterion_id]?.description || "");
            const selectedIds = new Set((block.evidence || []).map((hit) => hit.chunk_uid));
            const otherCandidates = (block.candidate_evidence || [])
              .filter((hit) => !selectedIds.has(hit.chunk_uid));
            return (
            <details className="evidence-block modern-evidence" key={block.criterion_id} open>
              <summary>
                <div className="evidence-summary-main">
                  <strong>{block.criterion}</strong>
                  <span className={`tag ${block.type}`}>{block.type}</span>
                </div>
                <div className="evidence-summary-meta">
                  <span className="meta-chip">Query: {block.query}</span>
                  <span className="meta-chip">{block.evidence?.length || 0} sent to assessment</span>
                </div>
              </summary>
              <div className="evidence-hits">
                {block.evidence.map((hit) => {
                  const cited = citedIds[block.criterion_id]?.has(hit.chunk_uid);
                  return (
                  <article className={`hit ${cited ? "cited" : ""}`} key={hit.chunk_uid}>
                    <div className="row space-between">
                      <span className="chunk-id">{hit.chunk_uid}{cited && <span className="badge green" style={{ marginLeft: 8 }}>Cited</span>}</span>
                      <span className="row" style={{ gap: 8, flexWrap: "wrap", justifyContent: "flex-end" }}>
                        <KeywordMatchStatus text={hit.text} terms={terms} />
                        <span className="muted small">Page {hit.page} · {hit.section} · similarity {Math.round((hit.similarity || 0) * 100)}%</span>
                      </span>
                    </div>
                    <p className="hit-text"><Highlight text={hit.text} terms={terms} /></p>
                  </article>
                );})}
                {!block.evidence.length && <div className="empty">No chunks retrieved for this criterion.</div>}
              </div>
              {!!otherCandidates.length && (
                <details className="reviewer-note">
                  <summary>Other retrieved candidates ({otherCandidates.length}) — not sent to the model</summary>
                  <div className="evidence-hits">
                    {otherCandidates.map((hit) => {
                      return (
                      <article className="hit" key={hit.chunk_uid}>
                        <div className="row space-between">
                          <span className="chunk-id">{hit.chunk_uid}</span>
                          <span className="row" style={{ gap: 8, flexWrap: "wrap", justifyContent: "flex-end" }}>
                            <KeywordMatchStatus text={hit.text} terms={terms} />
                            <span className="muted small">
                              Page {hit.page} · {hit.section} · similarity {Math.round((hit.similarity || 0) * 100)}%
                            </span>
                          </span>
                        </div>
                        <p className="hit-text"><Highlight text={hit.text} terms={terms} /></p>
                      </article>
                      );
                    })}
                  </div>
                </details>
              )}
            </details>
          );})}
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
              <strong>{rec.text || (run.status === "manual_review" ? "Manual review required" : "No advisory available")}</strong>
              {!rec.text && <p style={{ margin: "6px 0" }}>The assessment did not complete. Review the resume evidence before deciding.</p>}
              <p className="muted small mb-0">{rec.disclaimer || "The human reviewer remains accountable for the final decision."}</p>
            </div>
            <StatusBadge value={run.status === "completed" ? "completed" : run.status} />
          </div>

          {run.human_decision ? (
            <div className="decision-box">
              <div className="panel-head">
                <h3>Final human decision: <StatusBadge value={run.human_decision.final_decision} /></h3>
                {canRecordDecision(user) && (
                  <button className="btn ghost small" onClick={() => {
                    setDecisionEdit({
                      final_decision: run.human_decision.final_decision,
                      rationale: run.human_decision.rationale,
                    });
                  }}>Edit decision</button>
                )}
              </div>
              {run.human_decision.is_override && <div className="override-chip">Recruiter override · original advisory preserved</div>}
              {decisionEdit && (
                <div className="stack decision-edit-form">
                  <label>Corrected decision
                    <select value={decisionEdit.final_decision} onChange={(e) => setDecisionEdit({
                      ...decisionEdit, final_decision: e.target.value,
                    })}>
                      <option value="shortlist">Shortlist for next round</option>
                      <option value="interview">Interview</option>
                      <option value="selected">Selected</option>
                      <option value="hold">On hold</option>
                      <option value="reject">Reject</option>
                    </select>
                  </label>
                  <label>Reason for the correction
                    <textarea rows={3} value={decisionEdit.rationale} onChange={(e) => setDecisionEdit({
                      ...decisionEdit, rationale: e.target.value,
                    })} />
                  </label>
                  <div className="row">
                    <button className="btn small" disabled={decisionEditBusy || !decisionEdit.rationale.trim()}
                            onClick={saveEditedDecision}>
                      {decisionEditBusy ? "Saving…" : "Save corrected decision"}
                    </button>
                    <button className="btn ghost small" disabled={decisionEditBusy} onClick={() => setDecisionEdit(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              )}
              <dl className="facts">
                <div><dt>Decision</dt><dd><StatusBadge value={run.human_decision.final_decision} /></dd></div>
                <div><dt>Original AI advisory</dt><dd>{run.human_decision.original_recommendation}</dd></div>
                <div><dt>Recorded by</dt><dd>user #{run.human_decision.reviewer_id}</dd></div>
                <div><dt>Recorded (IST)</dt><dd>{formatIST(run.human_decision.created_at)}</dd></div>
              </dl>
              <div className="stat-label">Reason recorded</div>
              <blockquote>{run.human_decision.rationale}</blockquote>
            </div>
          ) : !reviewable ? (
            <div className="empty">This run is not awaiting a human decision (status: {run.status}).</div>
          ) : !canRecordDecision(user) ? (
            <div className="empty">
              Only the recruiter records the final decision. You are signed in as{" "}
              {rolesFor(user).join(", ").replaceAll("_", " ")}. You can still inspect every cited source.
            </div>
          ) : (
            <div className="stack review-form">
              <div className="grid-2">
                <label>Final decision
                  <select value={review.final_decision} onChange={(e) => setReview({ ...review, final_decision: e.target.value })}>
                    <option value="shortlist">Shortlist for next round</option>
                    <option value="interview">Interview</option>
                    <option value="selected">Selected</option>
                    <option value="hold">On hold</option>
                    <option value="reject">Reject</option>
                  </select>
                </label>
                <label>Reason for this decision
                  <select className="reason-select" value={review.reason}
                          onChange={(e) => setReview({ ...review, reason: e.target.value })}>
                    {DECISION_REASONS.map((reason) => <option key={reason} value={reason}>{reason}</option>)}
                  </select>
                </label>
              </div>
              <label>Additional notes (optional)
                <textarea
                  rows={3}
                  value={review.notes}
                  onChange={(e) => setReview({ ...review, notes: e.target.value })}
                  placeholder="For example: skills align well; interview panel should probe the SQL gap."
                />
              </label>
              <p className="muted small mb-0">
                The reason and any notes are stored with your decision. You do not need to write a formal
                justification.
              </p>
              <div className="row">
                <button className="btn" disabled={busy || !review.reason} onClick={() => submitReview("accept")}>
                  Record final decision
                </button>
                <button className="btn ghost" disabled={busy || run.reanalysis_count >= 2} onClick={() => submitReview("request_reanalysis")}>
                  Request re-analysis ({run.reanalysis_count}/2)
                </button>
              </div>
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

              <div className="ai-summary-panel" style={{ marginBottom: 16 }}>
                <h3>Key candidate evidence</h3>
                <p className="ai-summary-text">
                  {report.candidate_summary || candidateSummary || "No qualitative summary was recorded for this run."}
                </p>
                <p className="muted small" style={{ margin: 0 }}>
                  Separated from the coverage number. This is decision support, not a decision.
                </p>
              </div>

              <div className="decision-box">
                <h3>Decision record</h3>
                {report.override && <div className="override-chip">Recruiter override · original AI advisory preserved</div>}
                <p><strong>Rationale:</strong> {report.human_decision.rationale}</p>
                <p className="muted small">
                  Recorded by: {report.reviewer?.name} ({report.reviewer?.role}) ·{" "}
                  {formatIST(report.human_decision.recorded_at)}
                </p>
                <p className="muted small mb-0">
                  Original AI advisory: {report.ai_recommendation?.code} — {report.ai_recommendation?.text}
                </p>
              </div>

              <div className="decision-box" id="candidate-communication">
                <h3>Post-decision candidate e-mail</h3>
                {!canCommunicateCandidates(user) ? (
                  <p className="muted small mb-0">
                    Recruiters and HR Operations prepare candidate communication. You can still read
                    the full decision record above.
                  </p>
                ) : (
                  <>
                <p className="muted small">
                  Review the message below. After you confirm, FairHire sends it through the configured
                  Gmail SMTP account and records the result in the audit trail.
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
                    {outreachBusy ? "Preparing…" : "Prepare message"}
                  </button>
                </div>
                {outreachMsg && <div className="alert info" style={{ marginTop: 10 }}>{outreachMsg}</div>}
                {draft && (
                  <div className="stack" style={{ marginTop: 12 }}>
                    <div className="row small">
                      <span className="badge blue">Ready for review</span>
                      <span className="muted">Review and edit the message before sending.</span>
                    </div>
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
                      <span>I have reviewed this message and confirm it may be sent through SMTP.</span>
                    </label>
                    {draft.delivery_mode !== "smtp" && (
                      <div className="alert error" role="status">
                        Gmail SMTP is not ready, so this email cannot be sent. Check the SMTP
                        configuration and restart the backend.
                      </div>
                    )}
                    <button className="btn" disabled={!confirmed || outreachBusy || draft.delivery_mode !== "smtp"}
                            onClick={sendCandidateEmail}>
                      {outreachBusy ? "Sending…" : "Send via Gmail SMTP"}
                    </button>
                  </div>
                )}

                <div className="delivery-history">
                  <div className="row space-between" style={{ gap: 10 }}>
                    <h4>Delivery history</h4>
                    <span className="muted small">{outbox.length} confirmed message{outbox.length === 1 ? "" : "s"}</span>
                  </div>
                  {!outbox.length ? (
                    <p className="muted small mb-0">
                      No confirmed e-mail has been recorded for this candidate yet. Nothing is sent
                      until the recruiter confirms an action.
                    </p>
                  ) : (
                    <ul className="delivery-list">
                      {outbox.map((message) => (
                        <li key={message.id}>
                          <div>
                            <strong>{message.subject}</strong>
                            <div className="muted small">
                              To {message.recipient} · {formatIST(message.created_at)} · outbox #{message.id}
                            </div>
                            <details className="message-body-preview">
                              <summary>View message</summary>
                              <pre>{message.body}</pre>
                            </details>
                          </div>
                          <span className={`badge ${message.delivery_mode === "simulated" ? "amber" : "green"}`}>
                            {message.delivery_mode === "simulated" ? "Simulated · no e-mail sent" : `Sent via ${message.delivery_mode}`}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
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
                      const pageRefs = a.page_refs?.length ? a.page_refs : live?.page_refs;
                      return (
                        <tr key={a.criterion_id}>
                          <td>{a.criterion_name || live?.criterion_name || `Criterion ${a.criterion_id}`}</td>
                          <td><StatusBadge value={a.status} /></td>
                          <td className="small">
                            p.{pageRefs?.join(", ") || "—"}
                            {isAdmin && <><br /><span className="muted">chunk {a.evidence_chunk_ids?.join(", ") || "—"}</span></>}
                          </td>
                          <td className="small">{a.supporting_text || <span className="muted">No supporting quote</span>}</td>
                          <td className="small">{a.explanation}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {isAdmin && (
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
              )}

              {isAdmin && (
                <div className="coverage-block">
                  <h3>Audit timeline</h3>
                  <ol className="timeline">
                    {(report.audit_timeline || []).map((e, i) => (
                      <li key={i}>
                        <span className="muted small">{formatIST(e.at)}</span>{" "}
                        <strong>{e.action}</strong> <span className="muted small">({e.actor_role})</span>
                      </li>
                    ))}
                  </ol>
                </div>
              )}

              {isAdmin && (
                <details className="coverage-block">
                  <summary style={{ cursor: "pointer", fontWeight: 650 }}>Run configuration</summary>
                  <pre>{JSON.stringify(report.configuration, null, 2)}</pre>
                </details>
              )}
            </div>
          )}
        </section>
      )}

      {actionCard && (
        <ActionCard
          screeningId={actionCard.screeningId}
          candidate={actionCard.candidate}
          recipient={actionCard.recipient}
          decision={actionCard.decision}
          canAssignToHr={canRecordDecision(user)}
          onClose={() => { setActionCard(null); load(); }}
          onDone={() => { setActionCard(null); load(); }}
        />
      )}
    </div>
  );
}
