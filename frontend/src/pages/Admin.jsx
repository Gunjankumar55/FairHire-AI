import React, { useEffect, useState } from "react";
import { api, fetchBlob } from "../api.js";
import { hasRole } from "../utils/access.js";

const ROLES = ["recruiter", "hiring_manager", "compliance", "system_admin"];
const ROLE_LABEL = {
  recruiter: "Recruiter",
  hiring_manager: "Hiring manager",
  compliance: "HR compliance",
  system_admin: "System administrator",
};

export default function Admin({ user }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");

  const load = () => api("/admin/overview").then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  const saveUser = async (row, patch) => {
    setBusy(String(row.id)); setError(""); setNotice("");
    try {
      const result = await api(`/admin/users/${row.id}`, { method: "PATCH", body: patch });
      setNotice(result.changed ? `${row.name} updated. They must sign in again for a role change.` : "No change.");
      await load();
    } catch (e) { setError(e.message); }
    finally { setBusy(""); }
  };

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
          <p>Manage user roles, their combined access, and read-only system settings.</p>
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
          <h2>Users &amp; roles</h2>
          <span className="pill">{data.counts.active_users} active</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Name</th><th>Email</th><th>Assigned roles</th><th>Effective access</th><th>Decisions</th><th>Active</th><th></th></tr></thead>
            <tbody>
              {data.users.map((u) => (
                <tr key={u.id}>
                  <td>{u.name}</td>
                  <td className="small">{u.email}</td>
                  <td>
                    <details>
                      <summary>{u.roles.map((r) => ROLE_LABEL[r]).join(", ")}</summary>
                      <div className="stack" style={{ marginTop: 8 }}>
                        {ROLES.map((r) => (
                          <label key={r} className="small" style={{ display: "flex", gap: 7, alignItems: "center" }}>
                            <input
                              type="checkbox"
                              checked={u.roles.includes(r)}
                              disabled={busy === String(u.id) || (u.roles.length === 1 && u.roles.includes(r))}
                              onChange={(e) => {
                                const roles = e.target.checked
                                  ? [...u.roles, r]
                                  : u.roles.filter((assigned) => assigned !== r);
                                saveUser(u, { roles });
                              }}
                            />
                            {ROLE_LABEL[r]}
                          </label>
                        ))}
                      </div>
                    </details>
                  </td>
                  <td>
                    <details>
                      <summary>View permissions</summary>
                      <ul className="plain-list small">
                        {Object.entries(u.effective_permissions)
                          .filter(([, actions]) => actions.length)
                          .map(([resource, actions]) => (
                            <li key={resource}>{data.resources[resource]}: {actions.join(", ")}</li>
                          ))}
                      </ul>
                    </details>
                  </td>
                  <td>{u.decisions_recorded}</td>
                  <td>
                    <input type="checkbox" checked={u.active} disabled={busy === String(u.id)}
                           onChange={(e) => saveUser(u, { active: e.target.checked })} />
                  </td>
                  <td className="muted small">{u.id === user.id ? "you" : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted small mb-0">{data.notes[1]}</p>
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
      <section className="panel">
        <h2>HR compliance role</h2>
        <p className="muted mb-0">
          HR Compliance can review fairness checks, evidence quality, validation incidents, and governance
          notes. This role does not make the recruiter's final candidate decision.
        </p>
      </section>
    </div>
  );
}
