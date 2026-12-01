import React, { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api.js";
import StatusBadge from "../components/StatusBadge.jsx";

const RESUME_SECTIONS = [
  ["Education", "education"],
  ["Experience", "experience"],
  ["Skills", "skills"],
  ["Projects listed on the resume", "projects"],
];

function pageLabel(pages) {
  return pages?.length ? `Resume page${pages.length === 1 ? "" : "s"} ${pages.join(", ")}` : "Page not recorded";
}

function comparisonTone(candidate, winnerReference) {
  if (!winnerReference) return "";
  return candidate.candidate_reference === winnerReference
    ? "comparison-winner"
    : "comparison-other";
}

function ResumeSections({ candidate, winnerReference }) {
  return (
    <div className="comparison-candidate-grid">
      {RESUME_SECTIONS.map(([label, key]) => (
        <section className={`comparison-section ${comparisonTone(candidate, winnerReference)}`} key={key}>
          <h3>{label}</h3>
          {candidate.sections[key]?.length ? candidate.sections[key].map((section, index) => (
            <div className="comparison-resume-quote" key={`${section.name}-${index}`}>
              <blockquote>{section.text}</blockquote>
              <div className="source-line">{pageLabel(section.pages)}</div>
            </div>
          )) : <p className="muted small">No parsed {label.toLowerCase()} section found.</p>}
        </section>
      ))}
    </div>
  );
}

export default function CandidateComparison() {
  const { id: jobId } = useParams();
  const [searchParams] = useSearchParams();
  const screeningIdsKey = searchParams.getAll("screening_ids").join(",");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const ids = screeningIdsKey.split(",").map(Number);
    if (ids.length !== 2 || ids.some((value) => !Number.isInteger(value) || value <= 0) || ids[0] === ids[1]) {
      setData(null);
      setError("Choose exactly two distinct candidates from the job pipeline.");
      return undefined;
    }

    let active = true;
    const query = new URLSearchParams();
    ids.forEach((screeningId) => query.append("screening_ids", screeningId));
    api(`/jobs/${jobId}/comparison?${query.toString()}`)
      .then((result) => {
        if (active) {
          setData(result);
          setError("");
        }
      })
      .catch((requestError) => { if (active) setError(requestError.message); });
    return () => { active = false; };
  }, [jobId, screeningIdsKey]);

  if (!data) {
    return (
      <div>
        <div className="row small" style={{ marginBottom: 10 }}><Link to={`/jobs/${jobId}`}>← Job pipeline</Link></div>
        {error ? <div className="alert error">{error}</div> : <div className="panel empty">Loading saved candidate evidence…</div>}
      </div>
    );
  }

  const [first, second] = data.candidates;
  const sharedCriteria = first.criteria;
  const winnerReference = data.ai_summary?.winner_reference || null;
  const winner = data.candidates.find(
    (candidate) => candidate.candidate_reference === winnerReference
  );

  return (
    <div className="candidate-comparison">
      <div className="row small" style={{ marginBottom: 10 }}><Link to={`/jobs/${jobId}`}>← Job pipeline</Link></div>
      <header className="page-head">
        <div>
          <h1>Candidate comparison</h1>
          <p>{data.job.title} · Approved criteria version {data.job.criteria_version}</p>
        </div>
      </header>
      <section className="panel comparison-ai-summary">
        <div className="panel-head">
          <div>
            <h2>AI summary: key points</h2>
            <p className="muted small mb-0">A short summary of existing assessment results and cited resume evidence.</p>
          </div>
          {data.ai_summary?.status === "available" && (
            <span className="pill">{data.ai_summary.provider} · {data.ai_summary.model}</span>
          )}
        </div>
        {winner && (
          <div className="comparison-winner-callout" role="status">
            <div className="comparison-winner-title">
              <span className="badge green">Evidence-based pick</span>
              <strong>{winner.candidate_label}</strong>
            </div>
            <p className="mb-0">{data.ai_summary.winner_rationale}</p>
          </div>
        )}
        {data.ai_summary?.status !== "available" ? (
          <div className="alert warn">
            {data.ai_summary?.message || "AI summary is unavailable. The saved comparison below is unchanged."}
          </div>
        ) : (
          <>
            {!winner && (
              <div className="alert info">
                {data.ai_summary.winner_rationale || "The saved evidence does not establish a clear distinction between the candidates."}
              </div>
            )}
            <div className="comparison-candidate-grid">
              {data.ai_summary.candidate_summaries.map((summary) => {
                const candidate = data.candidates.find(
                  (row) => row.candidate_reference === summary.candidate_reference
                );
                return (
                  <article
                    className={`comparison-summary-card ${candidate ? comparisonTone(candidate, winnerReference) : ""}`}
                    key={summary.candidate_reference}
                  >
                    <h3>{candidate?.candidate_label || summary.candidate_reference}</h3>
                    {summary.key_points.length ? (
                      <ul>{summary.key_points.map((point, index) => <li key={index}>{point}</li>)}</ul>
                    ) : <p className="muted small">No concise summary points were returned.</p>}
                  </article>
                );
              })}
            </div>
            {!!data.ai_summary.shared_observations?.length && (
              <div className="comparison-shared-summary">
                <h3>Shared observations</h3>
                <ul>{data.ai_summary.shared_observations.map((point, index) => <li key={index}>{point}</li>)}</ul>
              </div>
            )}
          </>
        )}
      </section>

      <section className="comparison-candidate-grid comparison-candidate-headings">
        {data.candidates.map((candidate) => (
          <article
            className={`panel comparison-candidate-heading ${comparisonTone(candidate, winnerReference)}`}
            key={candidate.screening_id}
          >
            <div className="comparison-heading-title">
              <h2>{candidate.candidate_label}</h2>
              {winnerReference && (
                <span className={`badge ${candidate.candidate_reference === winnerReference ? "green" : "slate"}`}>
                  {candidate.candidate_reference === winnerReference ? "Evidence pick" : "Other candidate"}
                </span>
              )}
            </div>
            <div className="muted small">{candidate.candidate_reference}</div>
            <div className="muted small">Screening #{candidate.screening_id}</div>
          </article>
        ))}
      </section>

      <section className="panel">
        <details className="comparison-details">
          <summary className="comparison-detail-summary">
            <strong>Full resume profiles</strong>
            <span className="muted small">Original extracted sections and page references</span>
          </summary>
          <div className="comparison-candidate-grid">
            {data.candidates.map((candidate) => (
              <ResumeSections
                candidate={candidate}
                winnerReference={winnerReference}
                key={candidate.screening_id}
              />
            ))}
          </div>
        </details>
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Approved job criteria</h2>
            <p className="muted small mb-0">Statuses and quotes are the existing saved assessment results; no reassessment is performed.</p>
          </div>
        </div>
        <div className="comparison-criteria-list">
          {sharedCriteria.map((criterion) => (
            <article className="comparison-criterion" key={criterion.id}>
              <div className="comparison-criterion-title">
                <h3>{criterion.name}</h3>
                <span className={`tag ${criterion.type}`}>{criterion.type}</span>
              </div>
              {criterion.description && <p className="muted small">{criterion.description}</p>}
              <div className="comparison-candidate-grid">
                {data.candidates.map((candidate) => {
                  const result = candidate.criteria.find((item) => item.id === criterion.id);
                  return (
                    <div
                      className={`comparison-criterion-result ${comparisonTone(candidate, winnerReference)}`}
                      key={candidate.screening_id}
                    >
                      <div className="comparison-result-label">{candidate.candidate_label}</div>
                      {result?.status ? <StatusBadge value={result.status} /> : <span className="badge slate">Not assessed</span>}
                      {result?.quote ? (
                        <>
                          <blockquote className="comparison-exact-quote">{result.quote}</blockquote>
                          <div className="source-line">{pageLabel(result.page_refs)}{result.section_refs?.length ? ` · ${result.section_refs.join(", ")}` : ""}</div>
                        </>
                      ) : (
                        <p className="muted small mb-0">No supporting resume quote was recorded for this criterion.</p>
                      )}
                    </div>
                  );
                })}
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="comparison-candidate-grid">
        {data.candidates.map((candidate) => (
          <details
            className={`panel comparison-evidence-panel ${comparisonTone(candidate, winnerReference)}`}
            key={candidate.screening_id}
          >
            <summary className="comparison-detail-summary">
              <strong>{candidate.candidate_label}: detailed strengths and gaps</strong>
              <span className="muted small">Stored quotes, projects and evidence gaps</span>
            </summary>
            <div className="comparison-evidence-content">
              <h3>Strengths evidenced against criteria</h3>
              {candidate.strengths.length ? (
                <ul className="comparison-evidence-list">
                  {candidate.strengths.map((strength) => (
                    <li key={strength.criterion_name}>
                      <strong>{strength.criterion_name}</strong> · <StatusBadge value={strength.status} />
                      <blockquote>{strength.quote}</blockquote>
                      <div className="source-line">{pageLabel(strength.page_refs)}</div>
                    </li>
                  ))}
                </ul>
              ) : <p className="muted small">No evidenced or partially evidenced criteria with saved quotes.</p>}

              <h3>Additional resume-listed strengths</h3>
              {candidate.additional_strengths.length ? (
                <ul className="comparison-evidence-list">
                  {candidate.additional_strengths.map((item, index) => (
                    <li key={`${item.name}-${index}`}>
                      <strong>{item.name}</strong>
                      <blockquote>{item.text}</blockquote>
                      <div className="source-line">{pageLabel(item.pages)}</div>
                    </li>
                  ))}
                </ul>
              ) : <p className="muted small">No certifications or achievements were parsed from this resume.</p>}

              <h3>Evidence gaps</h3>
              {candidate.evidence_gaps.length ? (
                <ul>{candidate.evidence_gaps.map((name) => <li key={name}>{name}: no supporting evidence was found in the saved assessment.</li>)}</ul>
              ) : <p className="muted small">No criteria were marked Not Evidenced.</p>}
              <p className="muted small mb-0">These gaps describe missing evidence in the resume, not a conclusion about the candidate.</p>
            </div>
          </details>
        ))}
      </section>
    </div>
  );
}
