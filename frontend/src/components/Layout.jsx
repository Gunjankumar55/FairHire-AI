import React, { useEffect, useState } from "react";
import { NavLink } from "react-router-dom";
import { hasAnyRole, hasPermission, rolesFor } from "../utils/access.js";

function Icon({ name, size = 18 }) {
  const paths = {
    dashboard: "M3 3h7v7H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 14h7v7H3z",
    jobs: "M3 7h18v13H3zM8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18",
    users: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75",
    runs: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
    shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zM9 12l2 2 4-4",
    chart: "M3 3v18h18M8 16V9M13 16V5M18 16v-6",
    settings: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06-2 3.46-.09-.03a1.7 1.7 0 0 0-1.8.2l-.1.06a1.7 1.7 0 0 0-.82 1.47V22h-4v-.09a1.7 1.7 0 0 0-.82-1.47l-.1-.06a1.7 1.7 0 0 0-1.8-.2l-.09.03-2-3.46.06-.06A1.7 1.7 0 0 0 4.6 15v-.1a1.7 1.7 0 0 0-1.1-1.56L3.4 13.3v-4l.1-.04A1.7 1.7 0 0 0 4.6 7.7V7.6a1.7 1.7 0 0 0-.34-1.88l-.06-.06 2-3.46.09.03a1.7 1.7 0 0 0 1.8-.2l.1-.06A1.7 1.7 0 0 0 9 1.5V1.4h4v.1a1.7 1.7 0 0 0 .82 1.47l.1.06a1.7 1.7 0 0 0 1.8.2l.09-.03 2 3.46-.06.06A1.7 1.7 0 0 0 17.4 7.6v.1a1.7 1.7 0 0 0 1.1 1.56l.1.04v4l-.1.04a1.7 1.7 0 0 0-1.1 1.56z",
    help: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM9.1 9a3 3 0 0 1 5.8 1c0 2-3 2.2-3 4M12 17h.01",
    history: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 2",
    logout: "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9",
    chevron: "M15 18l-6-6 6-6",
  };
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
         strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={paths[name] || paths.dashboard} />
    </svg>
  );
}

const links = [
  { to: "/", label: "Dashboard", icon: "dashboard", end: true, resource: "screenings_reports" },
  { to: "/jobs", label: "Jobs & criteria", icon: "jobs", resource: "jobs_criteria" },
  { to: "/candidates", label: "Candidates", icon: "users", roles: ["recruiter", "hiring_manager"], resource: "candidates_resumes" },
  { to: "/screening", label: "Screening runs", icon: "runs", resource: "screenings_reports" },
  { to: "/hr", label: "HR operations", icon: "users", resource: "hr_operations" },
  { to: "/mail-history", label: "Mail delivery history", icon: "history", resource: "hr_operations" },
  { to: "/hr/approvals", label: "Letter approvals", icon: "shield", roles: ["hiring_manager"], resource: "jobs_criteria" },
  { to: "/admin", label: "Administration", icon: "settings", roles: ["system_admin"], resource: "users_settings" },
  { to: "/ai-usage", label: "AI token usage", icon: "chart", roles: ["system_admin"], resource: "users_settings" },
  { to: "/how-it-works", label: "How it works", icon: "help", roles: ["system_admin"], resource: "screenings_reports" },
  { to: "/audit", label: "Audit logs", icon: "history", roles: ["system_admin"], resource: "audit_logs" },
];

const roleLabel = {
  recruiter: "Recruiter",
  hiring_manager: "Hiring manager",
  hr_operations: "HR Operations",
  system_admin: "System administrator",
};

export default function Layout({ user, onLogout, children }) {
  const assignedRoles = rolesFor(user);
  const visible = links.filter((l) =>
    (!l.roles || hasAnyRole(user, l.roles) || assignedRoles.includes("system_admin")) &&
    (!l.resource || hasPermission(user, l.resource, "read"))
  );
  const roleNames = assignedRoles.map((role) => roleLabel[role] || role).join(" · ");
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem("fairhire_sidebar_collapsed") === "1"; } catch { return false; }
  });
  useEffect(() => {
    try { localStorage.setItem("fairhire_sidebar_collapsed", collapsed ? "1" : "0"); } catch { /* ignore */ }
  }, [collapsed]);

  return (
    <div className={`app-shell ${collapsed ? "collapsed" : ""}`}>
      <aside className="sidebar">
        <div className="brand">
          <img className="brand-logo" src="/fairhire-logo.png" alt="FairHire AI" />
        </div>

        <div className="nav-section">Workspace</div>
        <nav>
          {visible.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.end} className="nav-link"
                     title={collapsed ? l.label : undefined}>
              <span className="nav-icon"><Icon name={l.icon} /></span>
              <span className="nav-label">{l.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div className="user-card">
            <div className="avatar">{(user?.name || "?").slice(0, 1)}</div>
            <div className="user-meta">
              <div className="user-name">{user?.name}</div>
              <div className="user-role">{roleNames}</div>
            </div>
          </div>
          <button className="btn ghost small sidebar-signout" onClick={onLogout} title="Sign out">
            <Icon name="logout" size={16} />
            <span className="nav-label">Sign out</span>
          </button>
        </div>
        <button className="sidebar-collapse" onClick={() => setCollapsed((v) => !v)}
                aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                aria-expanded={!collapsed}
                title={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
          <Icon name="chevron" size={16} />
        </button>
      </aside>
      <main className="main">
        <div className="topbar">
          <div className="topbar-left">
            <span className="topbar-note">
              AI assists. A recruiter records every shortlist, interview, hold, reject, or selection decision.
            </span>
          </div>
          <span className="role-pill">{roleNames}</span>
        </div>
        {children}
      </main>
    </div>
  );
}
