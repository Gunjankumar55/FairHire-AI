import React, { useEffect, useState } from "react";
import { api, fetchBlob } from "../api.js";
import { hasRole } from "../utils/access.js";

const ACTIONS = ["read", "write", "delete"];

export default function Admin({ user }) {
  const [data, setData] = useState(null);
  const [permissionDrafts, setPermissionDrafts] = useState({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");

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

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Administration</h1>
          <p>Manage each account’s resource access with clear read, write, and delete permissions.</p>
        </div>
        <button className="btn ghost" onClick={exportAudit}>Export audit CSV</button>
      </header>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}

      <div className="stat-grid">
        <div className="stat-card"><div className="stat-value">{data.counts.users}</div><div className="stat-label">Users</div></div>
        <div className="stat-card"><div className="stat-value">{data.counts.jobs}</div><div className="stat-label">Jobs</div></div>
        <div className="stat-card"><div className="stat-value">{data.counts.screenings}</div><div className="stat-label">Screening runs</div></div>
        <div className="stat-card"><div className="stat-value">{data.counts.audit_events}</div><div className="stat-label">Audit events</div></div>
      </div>

      <section className="panel">
        <div className="panel-head">
          <h2>Users &amp; permissions</h2>
          <span className="pill">{data.counts.active_users} active</span>
        </div>
        <p className="muted small">
          Grant only the access each person needs. Workflow-specific actions such as final recruiter
          decisions and letter approval remain protected separately.
        </p>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Name</th><th>Email</th><th>Resource access</th><th>Decisions</th><th>Active</th></tr></thead>
            <tbody>
              {data.users.map((u) => (
                <tr key={u.id}>
                  <td>{u.name}</td>
                  <td className="small">{u.email}</td>
                  <td>
                    <details className="permission-editor">
                      <summary>Edit access</summary>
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
                      {u.id === user.id && <p className="muted small">Your own Users &amp; settings read/write access is required and cannot be removed.</p>}
                      <div className="row">
                        <button className="btn small" disabled={busy === String(u.id)} onClick={() => savePermissions(u)}>Save permissions</button>
                        <button className="btn ghost small" disabled={busy === String(u.id)} onClick={() => resetPermissions(u)}>Reset changes</button>
                      </div>
                    </details>
                  </td>
                  <td>{u.decisions_recorded}</td>
                  <td>
                    <input type="checkbox" aria-label={`Active account for ${u.name}`}
                           checked={u.active} disabled={busy === String(u.id) || u.id === user.id}
                           onChange={(e) => saveUser(u, { active: e.target.checked })} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted small mb-0">Permission changes take effect immediately. Inactive accounts cannot sign in.</p>
      </section>

      <div className="two-col">
        <section className="panel">
          <h2>Model configuration</h2>
          <p className="muted small">Read-only settings loaded when the backend started.</p>
          <dl className="facts">
            <div><dt>Provider</dt><dd>{model.llm_provider}<small className="muted"> · AI service used for assessment.</small></dd></div>
            <div><dt>Model</dt><dd>{model.llm_model}<small className="muted"> · Primary model for evidence summaries.</small></dd></div>
            <div><dt>Fallbacks</dt><dd>{model.llm_fallback_models.join(", ") || "none"}<small className="muted"> · Tried if the primary model is unavailable.</small></dd></div>
            <div><dt>Backup provider (planned)</dt><dd>{model.backup_llm_provider || "not configured"}<small className="muted"> · Placeholder only; not used for live requests yet.</small></dd></div>
            <div><dt>Backup model (planned)</dt><dd>{model.backup_llm_model || "not configured"}<small className="muted"> · Can be set to a compatible Z.ai Flash model when configured.</small></dd></div>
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
