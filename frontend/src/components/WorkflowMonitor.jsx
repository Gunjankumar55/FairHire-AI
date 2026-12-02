import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

const FLOW_TONE = {
  completed: "green",
  paused: "amber",
  running: "blue",
  skipped: "slate",
  pending: "slate",
};

export default function WorkflowMonitor() {
  const [flow, setFlow] = useState(null);
  const [flowRun, setFlowRun] = useState(null);
  const [flowRunId, setFlowRunId] = useState(null);
  const [flowAuto, setFlowAuto] = useState(true);
  const [flowBusy, setFlowBusy] = useState(false);
  const [error, setError] = useState("");
  const flowIdRef = useRef(null);

  const loadFlowRun = async (runId) => {
    if (!runId) { setFlowRun(null); return; }
    flowIdRef.current = runId;
    setFlowRunId(runId);
    try {
      setFlowRun(await api(`/admin/workflow/runs/${runId}`));
      setError("");
    } catch (e) {
      setFlowRun(null);
      setError(e.message);
    }
  };

  const loadFlow = async () => {
    setFlowBusy(true);
    try {
      const result = await api("/admin/workflow/activity");
      setFlow(result);
      const preferred = flowIdRef.current
        && result.runs.some((row) => row.id === flowIdRef.current)
        ? flowIdRef.current
        : result.runs[0]?.id || null;
      if (preferred) await loadFlowRun(preferred);
      else {
        setFlowRun(null);
        setFlowRunId(null);
        flowIdRef.current = null;
        setError("");
      }
    } catch (e) {
      setError(e.message);
    } finally {
      setFlowBusy(false);
    }
  };

  useEffect(() => {
    loadFlow();
    if (!flowAuto) return undefined;
    const timer = setInterval(loadFlow, 5000);
    return () => clearInterval(timer);
  }, [flowAuto]);

  return (
    <section className="panel workflow-monitor">
      <div className="panel-head">
        <div>
          <h2>Live screening workflow · technical view</h2>
          <p className="muted small mb-0">
            Read directly from the LangGraph SQLite checkpoints. This view does not start, resume, or change a run.
          </p>
        </div>
        <div className="row" style={{ gap: 8, alignItems: "center" }}>
          <label className="row" style={{ gap: 6, alignItems: "center" }}>
            <input type="checkbox" checked={flowAuto} onChange={(e) => setFlowAuto(e.target.checked)} />
            <span className="small">Auto-refresh</span>
          </label>
          <button className="btn ghost small" disabled={flowBusy} onClick={loadFlow}>
            {flowBusy ? "Refreshing…" : "Refresh now"}
          </button>
        </div>
      </div>

      {error && <div className="alert error">{error}</div>}
      {!flow?.runs?.length && !error && (
        <div className="empty">No screening run yet. Start a screening to see its nodes here.</div>
      )}

      {flow?.runs?.length > 0 && (
        <>
          {flowRun && (
            <>
              <div className="workflow-run-head">
                <div>
                  <strong>Run #{flowRun.run.id}</strong> · {flowRun.run.candidate_reference} · {flowRun.run.job_title}
                  <div className="muted small">
                    Checkpoint {flowRun.checkpoint_steps} step{flowRun.checkpoint_steps === 1 ? "" : "s"}
                    {flowRun.last_checkpoint_at ? ` · last write ${flowRun.last_checkpoint_at}` : ""}
                  </div>
                </div>
                <div className="row" style={{ gap: 8 }}>
                  <span className={`badge ${flowRun.run.status === "completed" ? "green" : flowRun.run.status === "awaiting_review" ? "amber" : "slate"}`}>
                    {flowRun.run.status.replaceAll("_", " ")}
                  </span>
                  {flowRun.paused && <span className="badge amber">Paused for human review</span>}
                </div>
              </div>

              <div className="workflow-nodes">
                {flowRun.nodes.map((node, index) => (
                  <div key={node.name} className={`workflow-node ${node.status}`}>
                    <div className="workflow-node-step">{index + 1}</div>
                    <div className="workflow-node-body">
                      <strong>{node.label}</strong>
                      <span className={`badge ${FLOW_TONE[node.status] || "slate"}`}>{node.status}</span>
                      <p className="muted small">{node.plain}</p>
                      <div className="workflow-node-meta">
                        {node.duration_seconds != null && <span>{node.duration_seconds}s</span>}
                        {node.finished_at && <span>{node.finished_at.slice(11, 19)} UTC</span>}
                      </div>
                    </div>
                  </div>
                ))}
              </div>

              {flowRun.paused && (
                <div className="alert warn" role="status">
                  <strong>Paused at {flowRun.nodes.find((node) => node.status === "paused")?.label || "human review"}.</strong>{" "}
                  {flowRun.interrupt?.message || "The workflow is waiting for an authorised recruiter to record a decision and rationale."}
                </div>
              )}
              {!!flowRun.state?.errors?.length && (
                <div className="alert error">
                  {flowRun.state.errors.map((item) => item.message || item.code).join(" · ")}
                </div>
              )}

              <div className="workflow-facts">
                <div className="workflow-fact-card">
                  <h3>1 · Evidence retrieval (RAG)</h3>
                  <dl className="facts">
                    <div><dt>Criteria searched</dt><dd>{flowRun.rag.criteria_count}</dd></div>
                    <div><dt>Passages selected</dt><dd>{flowRun.rag.passages_selected} from {flowRun.rag.evidence_blocks} criteria</dd></div>
                    <div><dt>Final top-k per criterion</dt><dd>{flowRun.rag.top_k}</dd></div>
                    <div><dt>Embedding model</dt><dd>{flowRun.rag.embedding_model || "—"}</dd></div>
                    <div><dt>Chunks indexed</dt><dd>{flowRun.rag.chunks_indexed ?? "—"}</dd></div>
                    <div><dt>Protected details removed</dt><dd>{flowRun.rag.protected_attributes_removed ? "Yes" : "No"}</dd></div>
                    <div><dt>Retrieval time</dt><dd>{flowRun.rag.retrieval_seconds != null ? `${flowRun.rag.retrieval_seconds}s` : "—"}</dd></div>
                  </dl>
                  {!!flowRun.rag.queries.length && (
                    <ul className="workflow-query-list">
                      {flowRun.rag.queries.map((query, index) => (
                        <li key={index}>
                          <strong>{query.criterion}</strong> <span className="muted small">({query.type})</span>
                          <div className="muted small">“{query.query}” · {query.passages} passage{query.passages === 1 ? "" : "s"}</div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="workflow-fact-card">
                  <h3>2 · Stored in the database</h3>
                  <dl className="facts">
                    <div><dt>Screening run</dt><dd>#{flowRun.database.screening_run_id}</dd></div>
                    <div><dt>Resume chunks</dt><dd>{flowRun.database.resume_chunks_stored} rows</dd></div>
                    <div><dt>Criterion assessments</dt><dd>{flowRun.database.assessments_stored} rows</dd></div>
                    <div><dt>Audit events</dt><dd>{flowRun.database.audit_events}</dd></div>
                    <div><dt>Checkpoint steps</dt><dd>{flowRun.database.checkpoint_steps}</dd></div>
                    <div><dt>Checkpoint file</dt><dd>{flowRun.database.checkpoint_file}</dd></div>
                  </dl>
                  <p className="muted small mb-0">
                    The graph state is persisted after every node, so the human-review pause survives a backend restart.
                  </p>
                </div>

                <div className="workflow-fact-card">
                  <h3>3 · Decision and audit</h3>
                  <dl className="facts">
                    <div><dt>Workflow status</dt><dd>{flowRun.state.workflow_status || "—"}</dd></div>
                    <div><dt>Evidence coverage</dt><dd>{flowRun.state.evidence_coverage?.percentage != null ? `${flowRun.state.evidence_coverage.percentage}%` : "—"}</dd></div>
                    <div><dt>AI advisory</dt><dd>{flowRun.state.ai_recommendation?.text || flowRun.state.ai_recommendation?.code || "—"}</dd></div>
                    <div><dt>Human decision</dt><dd>{flowRun.state.human_decision_recorded ? "Recorded" : "Not yet recorded"}</dd></div>
                    <div><dt>Re-analysis attempts</dt><dd>{flowRun.state.reanalysis_count}</dd></div>
                  </dl>
                  {flowRun.state.validation?.flags?.length > 0 && (
                    <p className="muted small mb-0">
                      {flowRun.state.validation.flags.length} validation warning(s) recorded for the reviewer.
                    </p>
                  )}
                </div>
              </div>
            </>
          )}

          <div className="table-wrap" style={{ marginTop: 14 }}>
            <table>
              <thead><tr><th>Run</th><th>Candidate</th><th>Job</th><th>Current node</th><th>Status</th><th /></tr></thead>
              <tbody>
                {flow.runs.map((row) => (
                  <tr key={row.id} className={flowRunId === row.id ? "workflow-selected-row" : ""}>
                    <td>#{row.id}</td>
                    <td>{row.candidate_reference}</td>
                    <td className="small">{row.job_title}</td>
                    <td className="small">
                      {row.checkpoint_error
                        ? <span className="badge red">checkpoint error</span>
                        : row.paused
                          ? <span className="badge amber">paused at {row.current_node}</span>
                          : row.current_node
                            ? <span className="badge blue">{row.current_node}</span>
                            : <span className="badge green">complete</span>}
                    </td>
                    <td className="small">{row.status.replaceAll("_", " ")}</td>
                    <td><button className="btn ghost small" onClick={() => loadFlowRun(row.id)}>Inspect</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
