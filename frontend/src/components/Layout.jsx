import React from "react";
import { NavLink } from "react-router-dom";

const links = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/jobs", label: "Jobs & Criteria" },
  { to: "/candidates", label: "Candidate Intake" },
  { to: "/screening", label: "Screening" },
  { to: "/evaluation", label: "Evaluation Lab" },
  { to: "/fairness", label: "Fairness Lab" },
  { to: "/audit", label: "Audit Logs" },
];

const roleLabel = {
  recruiter: "Recruiter",
  hiring_manager: "Hiring Manager",
  reviewer: "Reviewer",
};

export default function Layout({ user, onLogout, children }) {
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">RL</div>
          <div>
            <div className="brand-name">RecruitLens</div>
            <div className="brand-tag">Evidence-first screening</div>
          </div>
        </div>
        <nav>
          {links.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.end} className="nav-link">
              {l.label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div className="demo-chip">Demo environment</div>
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
            Decision support only · a human reviewer records every final decision
          </span>
          <span className={`role-pill role-${user?.role}`}>{roleLabel[user?.role]}</span>
        </div>
        {children}
      </main>
    </div>
  );
}
