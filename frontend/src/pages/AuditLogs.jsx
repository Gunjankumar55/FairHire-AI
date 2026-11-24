import React, { useEffect, useState } from "react";
import { api } from "../api.js";

export default function AuditLogs() {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");

  useEffect(() => { api("/audit-logs").then(setRows).catch((e) => setError(e.message)); }, []);
  const shown = rows.filter((r) => !filter || `${r.action} ${r.actor_role} ${r.entity_type}`.toLowerCase().includes(filter.toLowerCase()));

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Audit Logs</h1>
          <p className="muted">Actor, role, action, entity, correlation id and outcome for every important event.</p>
        </div>
        <input className="search" placeholder="Filter actions…" value={filter} onChange={(e) => setFilter(e.target.value)} />
      </header>
      {error && <div className="alert error">{error}</div>}
      <section className="panel">
        {!shown.length && <div className="empty">No audit events yet.</div>}
        {!!shown.length && (
          <table>
            <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Entity</th><th>Correlation ID</th><th>Outcome</th></tr></thead>
            <tbody>
              {shown.map((e) => (
                <tr key={e.id}>
                  <td className="muted small">{e.created_at ? new Date(e.created_at).toLocaleString() : "—"}</td>
                  <td>{e.actor_role}{e.actor_id ? ` #${e.actor_id}` : ""}</td>
                  <td><code>{e.action}</code></td>
                  <td>{e.entity_type}{e.entity_id ? ` #${e.entity_id}` : ""}</td>
                  <td className="muted small">{e.correlation_id || "—"}</td>
                  <td><span className={`badge ${e.outcome === "success" ? "green" : "red"}`}>{e.outcome}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
