import React, { useEffect, useRef, useState } from "react";
import { api, fetchBlob } from "../api.js";
import { hasRole } from "../utils/access.js";

const ACTIONS = ["read", "write", "delete"];
const FLOW_TONE = {
  completed: "green",
  paused: "amber",
  running: "blue",
  skipped: "slate",
  pending: "slate",
};
const ROLE_TONE = {
  recruiter: "blue",
  hiring_manager: "green",
  hr_operations: "amber",
  system_admin: "slate",
};

function accessSummary(permissions) {
  const areas = Object.entries(permissions || {}).filter(([, actions]) => actions.length);
  if (!areas.length) return "No access";
  return `${areas.length} area${areas.length === 1 ? "" : "s"}`;
}

export default function Admin({ user }) {
  const [data, setData] = useState(null);
  const [permissionDrafts, setPermissionDrafts] = useState({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [flow, setFlow] = useState(null);
  const [flowRun, setFlowRun] = useState(null);
  const [flowRunId, setFlowRunId] = useState(null);
  const [flowAuto, setFlowAuto] = useState(true);
  const [flowBusy, setFlowBusy] = useState(false);
  const flowIdRef = useRef(null);

  const load = async () => {
    try {
      const result = await api("/admin/overview");
      setData(result);
      setPermissionDrafts(Object.fromEntries(
        result.users.map((row) => [row.id, row.permissions])
      ));
      setError("");
    } catch (e) { setError(e.message); }
  };
  useEffect(() => { load(); }, []);

  const loadFlowRun = async (runId) => {
    if (!runId) { setFlowRun(null); return; }
    flowIdRef.current = runId;
    setFlowRunId(runId);
    try {
      setFlowRun(await api(`/admin/workflow/runs/${runId}`));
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
      else { setFlowRun(null); setFlowRunId(null); flowIdRef.current = null; }
    } catch (e) {
      setError(e.message);
    } finally {
      setFlowBusy(false);
    }
  };

  useEffect(() => {
    if (!data) return undefined;
    loadFlow();
    if (!flowAuto) return undefined;
    const timer = setInterval(loadFlow, 5000);
    return () => clearInterval(timer);
  }, [data, flowAuto]);

  const saveUser = async (row, patch) => {
    setBusy(String(row.id)); setError(""); setNotice("");
    try {
      const result = await api(`/admin/users/${row.id}`, { method: "PATCH", body: patch });
      setNotice(result.changed ? `${row.name} updated. ${result.note}` : "No change.");
      await load();
    } catch (e) { setError(e.message); }
    finally { setBusy(""); }
  };

  const changePermission = (userId, resource, action, checked) => {
    setPermissionDrafts((current) => {
      const next = { ...current[userId] };
      const actions = next[resource] || [];
      next[resource] = checked
        ? [...new Set([...actions, action])].sort()
        : actions.filter((value) => value !== action);
      return { ...current, [userId]: next };
    });
  };

  const savePermissions = (row) => saveUser(row, { permissions: permissionDrafts[row.id] });
  const resetPermissions = (row) => setPermissionDrafts((current) => ({
    ...current,
    [row.id]: row.permissions,
  }));

  const exportAudit = async () => {
    setError("");
    try {
      const blob = await fetchBlob("/audit-logs/export");
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `fairhire-audit-${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) { setError(e.message); }
  };

  if (!hasRole(user, "system_admin")) {
    return (
      <div>
        <header className="page-head"><h1>Administration</h1></header>
        <div className="panel empty">Only the system administrator can open this dashboard.</div>
      </div>
    );
  }
  if (error && !data) return <div className="panel empty">{error}</div>;
  if (!data) return <div className="panel empty">Loading administration…</div>;

  const model = data.model_configuration;
  const me = data.users.find((row) => row.id === user.id);
  const activeUsers = data.users.filter((row) => row.active);
  const archivedUsers = data.users.filter((row) => !row.active);

  const renderRows = (rows) => rows.map((u) => (
    <tr key={u.id}>
      <td>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <strong>{u.name}</strong>
          {u.id === user.id && <span className="badge blue">You</span>}
          {!u.active && <span className="badge slate">Inactive</span>}
        </div>
        <div className="muted small">{u.email}</div>
      </td>
      <td><span className={`badge ${ROLE_TONE[u.role] || "slate"}`}>{u.role_label}</span></td>
      <td>
        <details className="permission-editor">
          <summary>{accessSummary(u.permissions)} · Edit</summary>
          <div className="table-wrap">
            <table className="permission-matrix">
              <thead><tr><th>Workspace area</th>{ACTIONS.map((action) => <th key={action}>{action}</th>)}</tr></thead>
              <tbody>
                {Object.entries(data.resources).map(([resource, label]) => (
                  <tr key={resource}>
                    <th scope="row">{label}</th>
                    {ACTIONS.map((action) => {
                      const locked = u.id === user.id &&
                        resource === "users_settings" &&
                        ["read", "write"].includes(action);
                      return (
                        <td key={action}>
                          <input
                            type="checkbox"
                            aria-label={`${label} ${action} for ${u.name}`}
                            checked={(permissionDrafts[u.id]?.[resource] || []).includes(action)}
                            disabled={busy === String(u.id) || locked}
                            onChange={(event) => changePermission(
                              u.id, resource, action, event.target.checked
                            )}
                          />
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {u.id === user.id && (
            <p className="muted small">Your own read and write access to Users &amp; settings is required and cannot be removed.</p>
          )}
          <div className="row">
            <button className="btn small" disabled={busy === String(u.id)} onClick={() => savePermissions(u)}>Save permissions</button>
            <button className="btn ghost small" disabled={busy === String(u.id)} onClick={() => resetPermissions(u)}>Reset changes</button>
          </div>
        </details>
      </td>
      <td>{u.decisions_recorded}</td>
      <td>
        {u.id === user.id ? (
          <span className="muted small">Current account</span>
        ) : (
          <label className="row" style={{ gap: 6, alignItems: "center" }}>
            <input type="checkbox" aria-label={`Active account for ${u.name}`}
                   checked={u.active} disabled={busy === String(u.id)}
                   onChange={(e) => saveUser(u, { active: e.target.checked })} />
            <span className="small">{u.active ? "Active" : "Inactive"}</span>
          </label>
        )}
      </td>
    </tr>
  ));

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Administration</h1>
          <p>Manage who can use FairHire and what each person is allowed to do.</p>
        </div>
        <button className="btn ghost" onClick={exportAudit}>Export audit CSV</button>
      </header>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}

      {me && (
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Your administrator account</h2>
              <p className="muted small mb-0">Signed in as {me.name} · {me.email}</p>
            </div>
            <span className={`badge ${ROLE_TONE[me.role] || "slate"}`}>{me.role_label}</span>
          </div>
          <ul className="flag-list">
            <li>You have full access to every workspace area and can manage the people listed below.</li>
            <li>Permission changes take effect immediately for the affected person.</li>
            <li>You cannot deactivate your own account or remove your own required access.</li>
            <li>Final candidate decisions, letter approvals, and audit history stay protected by their own workflow rules.</li>
          </ul>
        </section>
      )}

      <div className="stat-grid">
        <div className="stat-card"><div className="stat-value">{data.counts.active_users}</div><div className="stat-label">Active users</div></div>
        <div className="stat-card"><div className="stat-value">{data.counts.jobs}</div><div className="stat-label">Jobs</div></div>
        <div className="stat-card"><div className="stat-value">{data.counts.screenings}</div><div className="stat-label">Screening runs</div></div>
        <div className="stat-card"><div className="stat-value">{data.counts.audit_events}</div><div className="stat-label">Audit events</div></div>
      </div>

      <section className="panel workflow-monitor">
        <div className="panel-head">
          <div>
            <h2>Live screening workflow · technical view</h2>
            <p className="muted small mb-0">
              Read directly from the LangGraph SQLite checkpoints. This view is for administrators and
              does not start, resume, or change a run.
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

        {!flow?.runs?.length && <div className="empty">No screening run yet. Start a screening to see its nodes here.</div>}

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
                    {(flowRun.interrupt?.message || "The workflow is waiting for an authorised recruiter to record a decision and rationale.")}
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
                      The graph state is persisted after every node, so the human-review pause survives a
                      backend restart.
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

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>People &amp; permissions</h2>
            <p className="muted small mb-0">
              <strong>Read</strong> = view · <strong>Write</strong> = create or edit · <strong>Delete</strong> = remove records.
            </p>
          </div>
          <span className="pill">{activeUsers.length} active</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Name &amp; email</th><th>Role</th><th>Permissions</th><th>Decisions</th><th>Status</th></tr></thead>
            <tbody>{renderRows(activeUsers)}</tbody>
          </table>
        </div>
        {activeUsers.length === 0 && <div className="empty">No active users.</div>}
        {archivedUsers.length > 0 && (
          <details className="permission-editor" style={{ marginTop: 16 }}>
            <summary>Show {archivedUsers.length} inactive account{archivedUsers.length === 1 ? "" : "s"}</summary>
            <p className="muted small">
              Inactive accounts cannot sign in. Reactivate one if the person returns.
            </p>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Name &amp; email</th><th>Role</th><th>Permissions</th><th>Decisions</th><th>Status</th></tr></thead>
                <tbody>{renderRows(archivedUsers)}</tbody>
              </table>
            </div>
          </details>
        )}
        <p className="muted small mb-0" style={{ marginTop: 12 }}>
          Workflow-specific actions such as final recruiter decisions and letter approval remain
          protected separately, even when a person has broad workspace access.
        </p>
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Roles at a glance</h2>
            <p className="muted small mb-0">Roles set sensible defaults; the permission editor above can fine-tune each person.</p>
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Role</th><th>What this role does</th><th>Default access</th></tr></thead>
            <tbody>
              {data.roles.map((role) => (
                <tr key={role.key}>
                  <td><span className={`badge ${ROLE_TONE[role.key] || "slate"}`}>{role.label}</span></td>
                  <td className="small">{role.summary}</td>
                  <td className="small">
                    {Object.entries(role.default_permissions)
                      .filter(([, actions]) => actions.length)
                      .map(([resource, actions]) => `${data.resources[resource]} (${actions.join(", ")})`)
                      .join(" · ") || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="two-col">
        <section className="panel">
          <h2>Model configuration</h2>
          <p className="muted small">Read-only settings loaded when the backend started.</p>
          <dl className="facts">
            <div><dt>Provider</dt><dd>{model.llm_provider}<small className="muted"> · AI service used for assessment.</small></dd></div>
            <div><dt>Model</dt><dd>{model.llm_model}<small className="muted"> · Primary model for evidence summaries.</small></dd></div>
            <div><dt>Fallbacks</dt><dd>{model.llm_fallback_models.join(", ") || "none"}<small className="muted"> · Tried if the primary model is unavailable.</small></dd></div>
            <div><dt>Backup provider</dt><dd>{model.backup_llm_provider || "not configured"}<small className="muted"> · Used automatically if the primary provider fails.</small></dd></div>
            <div><dt>Backup model</dt><dd>{model.backup_llm_model || "not configured"}<small className="muted"> · OpenAI-compatible endpoint, tried after the primary.</small></dd></div>
            <div><dt>Provider fallback</dt><dd>{model.llm_fallback_on_error ? "Enabled" : "Disabled"}<small className="muted"> · Keeps failed provider runs reviewable.</small></dd></div>
            <div><dt>Gemini API key</dt><dd>{model.gemini_api_key_configured ? "Configured (value hidden)" : "Not configured"}<small className="muted"> · Secret value is never displayed.</small></dd></div>
            <div><dt>Prompt version</dt><dd>{model.prompt_version}<small className="muted"> · Identifies the instructions used by this run.</small></dd></div>
            <div><dt>Embeddings</dt><dd>{model.embedding_model}<small className="muted"> · Local model used to find similar resume passages.</small></dd></div>
            <div><dt>Final evidence</dt><dd>{model.top_k}<small className="muted"> · Maximum passages sent to assessment per criterion.</small></dd></div>
            <div><dt>Retrieval pool</dt><dd>{model.retrieval_candidate_k}<small className="muted"> · Candidates deduplicated and diversified before final selection.</small></dd></div>
            <div><dt>PII engine</dt><dd>{model.pii_engine}<small className="muted"> · Masks personal data before model use.</small></dd></div>
            <div><dt>Upload limits</dt><dd>{model.max_upload_mb} MB · {model.max_pages} pages<small className="muted"> · Maximum accepted resume size.</small></dd></div>
            <div><dt>Re-analysis cap</dt><dd>{model.max_reanalysis}<small className="muted"> · Limits repeated workflow retries.</small></dd></div>
          </dl>
          <p className="muted small mb-0">{data.notes[0]}</p>
        </section>

        <section className="panel">
          <h2>Policy</h2>
          <dl className="facts">
            <div><dt>Final decisions</dt><dd>{Object.values(data.policy.decision_options).join(", ")}</dd></div>
            <div><dt>Decision reason</dt><dd>{data.policy.mandatory_rationale ? "Required; extra notes are optional." : "Optional"}</dd></div>
            <div><dt>Report before decision</dt><dd>{data.policy.report_before_decision}</dd></div>
            <div><dt>Protected attributes removed</dt><dd>{String(data.policy.protected_attributes_removed_before_embedding)}</dd></div>
          </dl>
          <h3>Prohibited criteria categories</h3>
          <div className="row" style={{ flexWrap: "wrap" }}>
            {data.policy.prohibited_criteria_categories.map((c) => <span key={c} className="badge amber">{c}</span>)}
          </div>
        </section>
      </div>

      <section className="panel">
        <h2>Most frequent audit actions</h2>
        <div className="row" style={{ flexWrap: "wrap" }}>
          {data.audit_actions.map((a) => (
            <span key={a.action} className="pill"><code>{a.action}</code> · {a.count}</span>
          ))}
        </div>
      </section>
    </div>
  );
}
