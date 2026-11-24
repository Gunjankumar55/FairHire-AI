import React, { useEffect, useMemo, useState } from "react";
import { api } from "../api.js";

const ROLE_LABEL = { recruiter: "Recruiter", hiring_manager: "Hiring manager", reviewer: "Reviewer" };

export default function AuditLogs({ user }) {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [outcome, setOutcome] = useState("all");

  useEffect(() => { api("/audit-logs").then(setRows).catch((e) => setError(e.message)); }, []);

  const shown = useMemo(() => rows.filter((r) => {
    if (outcome !== "all" && r.outcome !== outcome) return false;
    if (!filter) return true;
    const hay = `${r.action} ${r.actor_name} ${r.actor_role} ${r.entity_type} ${r.entity_id} ${r.correlation_id}`.toLowerCase();
    return hay.includes(filter.toLowerCase());
  }), [rows, filter, outcome]);

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Audit logs</h1>
          <p>
            Append-only trail of every meaningful action. Each row shows the actor, role, entity and who
            is allowed to see it. Your view is filtered by your role.
          </p>
        </div>
        <input className="search" placeholder="Filter actor, action, entity…" value={filter} onChange={(e) => setFilter(e.target.value)} />
      </header>

      {error && <div className="alert error">{error}</div>}

      <div className="callout-note" style={{ marginBottom: 18 }}>
        <strong>Access policy:</strong> operational events (job creation, approvals, uploads, workflow
        steps) are visible to all three roles. Final-decision events are visible to reviewers and hiring
        managers only. You are signed in as {ROLE_LABEL[user?.role] || user?.role}.
      </div>

      <section className="panel">
        <div className="panel-head">
          <h2>Events</h2>
          <div className="row">
            <select value={outcome} onChange={(e) => setOutcome(e.target.value)} style={{ maxWidth: 160 }}>
              <option value="all">All outcomes</option>
              <option value="success">Success</option>
              <option value="error">Error</option>
            </select>
            <span className="muted small">{shown.length} of {rows.length}</span>
          </div>
        </div>

        {!shown.length && <div className="empty">No audit events match this filter.</div>}
        {!!shown.length && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Time</th><th>Actor</th><th>Action</th><th>Entity</th><th>Visible to</th><th>Outcome</th></tr>
              </thead>
              <tbody>
                {shown.map((e) => (
                  <tr key={e.id}>
                    <td className="muted small nowrap">{e.created_at ? new Date(e.created_at).toLocaleString() : "—"}</td>
                    <td>
                      <strong>{e.actor_name || `User #${e.actor_id}`}</strong>
                      <div className="muted small">{ROLE_LABEL[e.actor_role] || e.actor_role}</div>
                    </td>
                    <td>
                      <code>{e.action}</code>
                      {e.detail && Object.keys(e.detail).length > 0 && (
                        <details style={{ marginTop: 4 }}>
                          <summary className="muted small" style={{ cursor: "pointer" }}>detail</summary>
                          <div className="detail-json">{JSON.stringify(e.detail)}</div>
                        </details>
                      )}
                    </td>
                    <td>
                      {e.entity_type}
                      {e.entity_id ? ` #${e.entity_id}` : ""}
                      <div className="muted small">{e.correlation_id || "—"}</div>
                    </td>
                    <td>
                      <div className="visibility-chips">
                        {(e.visible_to || []).map((r) => (
                          <span key={r} className={`badge ${r === "reviewer" ? "green" : r === "hiring_manager" ? "amber" : "blue"}`}>
                            {ROLE_LABEL[r] || r}
                          </span>
                        ))}
                      </div>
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
