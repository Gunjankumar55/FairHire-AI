import React from "react";
import { NavLink } from "react-router-dom";

const links = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/jobs", label: "Jobs & criteria" },
  { to: "/candidates", label: "Candidates", roles: ["recruiter"] },
  { to: "/screening", label: "Screening runs" },
  { to: "/compliance", label: "Compliance", roles: ["compliance", "system_admin", "hiring_manager"] },
  { to: "/admin", label: "Administration", roles: ["system_admin"] },
  { to: "/how-it-works", label: "How it works" },
  { to: "/evaluation", label: "Evaluation" },
  { to: "/audit", label: "Audit logs" },
];

const roleLabel = {
  recruiter: "Recruiter",
  hiring_manager: "Hiring manager",
  compliance: "HR compliance",
  system_admin: "System administrator",
};

export default function Layout({ user, onLogout, children }) {
  const visible = links.filter((l) => !l.roles || l.roles.includes(user?.role));
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">FH</div>
          <div>
            <div className="brand-name">FairHire AI</div>
            <div className="brand-tag">Evidence-first screening</div>
          </div>
        </div>
        <div className="nav-section">Workspace</div>
        <nav>
          {visible.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.end} className="nav-link">
              <span className="nav-dot" />
              {l.label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div className="demo-chip">Demo environment · synthetic data</div>
          <div className="user-card">
            <div className="avatar">{(user?.name || "?").slice(0, 1)}</div>
            <div>
              <div className="user-name">{user?.name}</div>
              <div className="user-role">{roleLabel[user?.role] || user?.role}</div>
            </div>
          </div>
          <button className="btn ghost small" onClick={onLogout}>
            Sign out
          </button>
        </div>
      </aside>
      <main className="main">
        <div className="topbar">
          <span className="topbar-note">
            AI assists. A person records every shortlist, interview, hold or reject decision.
          </span>
          <span className={`role-pill role-${user?.role}`}>{roleLabel[user?.role] || user?.role}</span>
        </div>
        {children}
      </main>
    </div>
  );
}
