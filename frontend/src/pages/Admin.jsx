import React, { useEffect, useState } from "react";
import { api, fetchBlob } from "../api.js";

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

  if (user?.role !== "system_admin") {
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
          <p>Users and roles, model configuration, policy and criterion taxonomy.</p>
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
            <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Decisions</th><th>Active</th><th></th></tr></thead>
            <tbody>
              {data.users.map((u) => (
                <tr key={u.id}>
                  <td>{u.name}</td>
                  <td className="small">{u.email}</td>
                  <td>
                    <select value={u.role} disabled={busy === String(u.id)}
                            onChange={(e) => saveUser(u, { role: e.target.value })}>
                      {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                    </select>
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
          <p className="muted small">Read-only view of the environment this process started with.</p>
          <dl className="facts">
            <div><dt>Provider</dt><dd>{model.llm_provider}</dd></div>
            <div><dt>Model</dt><dd>{model.llm_model}</dd></div>
            <div><dt>Fallbacks</dt><dd>{model.llm_fallback_models.join(", ") || "none"}</dd></div>
            <div><dt>Prompt version</dt><dd>{model.prompt_version}</dd></div>
            <div><dt>Embeddings</dt><dd>{model.embedding_model}</dd></div>
            <div><dt>Top-k</dt><dd>{model.top_k}</dd></div>
            <div><dt>PII engine</dt><dd>{model.pii_engine}</dd></div>
            <div><dt>Upload limits</dt><dd>{model.max_upload_mb} MB · {model.max_pages} pages</dd></div>
            <div><dt>Re-analysis cap</dt><dd>{model.max_reanalysis}</dd></div>
          </dl>
          <p className="muted small mb-0">{data.notes[0]}</p>
        </section>

        <section className="panel">
          <h2>Policy</h2>
          <dl className="facts">
            <div><dt>Decisions</dt><dd>{data.policy.decision_options.join(", ")}</dd></div>
            <div><dt>Mandatory rationale</dt><dd>{String(data.policy.mandatory_rationale)}</dd></div>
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
        <h2>Criterion taxonomy</h2>
        {!data.taxonomy.length && <div className="empty">No criteria have been created yet.</div>}
        {!!data.taxonomy.length && (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Criterion</th><th>Uses</th><th>Mandatory</th><th>Preferred</th></tr></thead>
              <tbody>
                {data.taxonomy.map((t) => (
                  <tr key={t.name}>
                    <td>{t.name}</td><td>{t.uses}</td><td>{t.mandatory}</td><td>{t.preferred}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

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
