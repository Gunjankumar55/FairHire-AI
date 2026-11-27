import React, { useEffect, useState } from "react";
import { api, fetchBlob } from "../api.js";
import { hasRole, rolesFor } from "../utils/access.js";
import { formatIST } from "../utils/formatDate.js";

const ROLE_LABEL = {
  recruiter: "Recruiter",
  hiring_manager: "Hiring manager",
  hr_operations: "HR Operations",
  system_admin: "System administrator",
  system: "System",
};

const EMPTY = { action: "", actor_role: "", outcome: "", date_from: "", date_to: "" };

function queryString(filters) {
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([k, v]) => {
    if (!v) return;
    if (k === "date_from") {
      params.set(k, new Date(`${v}T00:00:00+05:30`).toISOString());
    } else if (k === "date_to") {
      params.set(k, new Date(`${v}T23:59:59.999+05:30`).toISOString());
    } else {
      params.set(k, v);
    }
  });
  const text = params.toString();
  return text ? `?${text}` : "";
}

export default function AuditLogs({ user }) {
  const [rows, setRows] = useState([]);
  const [filters, setFilters] = useState(EMPTY);
  const [applied, setApplied] = useState(EMPTY);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const isAdmin = hasRole(user, "system_admin");

  useEffect(() => {
    setBusy(true);
    api(`/audit-logs${queryString(applied)}`)
      .then(setRows)
      .catch((e) => setError(e.message))
      .finally(() => setBusy(false));
  }, [applied]);

  const apply = (e) => {
    e?.preventDefault();
    setError("");
    setApplied({ ...filters });
  };

  const reset = () => {
    setFilters(EMPTY);
    setApplied(EMPTY);
    setError("");
    setNotice("Filters cleared.");
  };

  const exportCsv = async () => {
    setError("");
    try {
      const blob = await fetchBlob(`/audit-logs/export${queryString(applied)}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `fairhire-audit-${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setError(e.message); }
  };

  const clearLogs = async () => {
    if (!window.confirm("Permanently delete all stored audit events? This cannot be undone. The deletion itself will be logged.")) return;
    setError(""); setNotice(""); setBusy(true);
    try {
      const result = await api("/audit-logs", { method: "DELETE" });
      setRows(await api(`/audit-logs${queryString(applied)}`));
      setNotice(`${result.deleted_count} stored event${result.deleted_count === 1 ? "" : "s"} deleted. The deletion event remains in the audit log.`);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Audit logs</h1>
          <p>
            Every meaningful action, newest first, shown in India Standard Time. Only a system
            administrator can open this page or permanently clear stored events.
          </p>
        </div>
        <div className="row">
          <button className="btn ghost" onClick={exportCsv}>Export CSV</button>
          {isAdmin && <button className="btn danger" disabled={busy} onClick={clearLogs}>Clear audit history</button>}
        </div>
      </header>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}

      <div className="callout-note" style={{ marginBottom: 18 }}>
        <strong>Access policy:</strong> this full audit view is limited to the system administrator.
        Every other role can export a timestamped CSV of their own actions from the Dashboard. Final
        decisions and candidate communication are only in the export when they belong to the signed-in user.
        You are signed in with{" "}
        {rolesFor(user).map((role) => ROLE_LABEL[role] || role).join(", ")} access.
      </div>

      <section className="panel">
        <form className="row" style={{ gap: 8, flexWrap: "wrap", marginBottom: 14 }} onSubmit={apply}>
          <input className="search" placeholder="Action contains…" value={filters.action}
                 onChange={(e) => setFilters({ ...filters, action: e.target.value })} />
          <select value={filters.actor_role} onChange={(e) => setFilters({ ...filters, actor_role: e.target.value })} style={{ maxWidth: 190 }}>
            <option value="">All roles</option>
            {Object.keys(ROLE_LABEL).map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
          </select>
          <select value={filters.outcome} onChange={(e) => setFilters({ ...filters, outcome: e.target.value })} style={{ maxWidth: 150 }}>
            <option value="">All outcomes</option>
            <option value="success">Success</option>
            <option value="error">Error</option>
          </select>
          <label className="small">From
            <input type="date" value={filters.date_from}
                   onChange={(e) => setFilters({ ...filters, date_from: e.target.value })} />
          </label>
          <label className="small">To
            <input type="date" value={filters.date_to}
                   onChange={(e) => setFilters({ ...filters, date_to: e.target.value })} />
          </label>
          <button className="btn small" disabled={busy}>{busy ? "Loading…" : "Apply filters"}</button>
          <button type="button" className="btn ghost small" onClick={reset}>Clear filters</button>
        </form>

        <div className="panel-head">
          <h2>Events</h2>
          <span className="muted small">{rows.length} visible event{rows.length === 1 ? "" : "s"}</span>
        </div>

        {!rows.length && <div className="empty">No audit events match this filter.</div>}
        {!!rows.length && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Time (IST)</th><th>Actor</th><th>Action</th><th>Related item</th><th>Outcome</th></tr>
              </thead>
              <tbody>
                {rows.map((e) => (
                  <tr key={e.id}>
                    <td className="muted small nowrap" title={e.created_at || ""}>
                      {e.created_at_ist || formatIST(e.created_at)}
                    </td>
                    <td>
                      <strong>{e.actor_name || `User #${e.actor_id}`}</strong>
                      <div className="muted small">{ROLE_LABEL[e.actor_role] || e.actor_role}</div>
                    </td>
                    <td>
                      <strong>{e.action_label || e.action}</strong>
                      {e.summary && <div className="muted small">{e.summary}</div>}
                      {isAdmin && e.detail && Object.keys(e.detail).length > 0 && (
                        <details style={{ marginTop: 4 }}>
                          <summary className="muted small" style={{ cursor: "pointer" }}>technical detail</summary>
                          <div className="detail-json">{JSON.stringify(e.detail)}</div>
                        </details>
                      )}
                    </td>
                    <td>
                      {e.entity_type}
                      {e.entity_id ? ` #${e.entity_id}` : ""}
                    </td>
                    <td><span className={`badge ${e.outcome === "success" ? "green" : "red"}`}>{e.outcome}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
