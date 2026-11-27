import React, { useEffect, useState } from "react";
import { NavLink } from "react-router-dom";
import { hasAnyRole, rolesFor } from "../utils/access.js";

function Icon({ name, size = 18 }) {
  const paths = {
    dashboard: "M3 3h7v7H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 14h7v7H3z",
    jobs: "M3 7h18v13H3zM8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18",
    users: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75",
    runs: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
    shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zM9 12l2 2 4-4",
    settings: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06-2 3.46-.09-.03a1.7 1.7 0 0 0-1.8.2l-.1.06a1.7 1.7 0 0 0-.82 1.47V22h-4v-.09a1.7 1.7 0 0 0-.82-1.47l-.1-.06a1.7 1.7 0 0 0-1.8-.2l-.09.03-2-3.46.06-.06A1.7 1.7 0 0 0 4.6 15v-.1a1.7 1.7 0 0 0-1.1-1.56L3.4 13.3v-4l.1-.04A1.7 1.7 0 0 0 4.6 7.7V7.6a1.7 1.7 0 0 0-.34-1.88l-.06-.06 2-3.46.09.03a1.7 1.7 0 0 0 1.8-.2l.1-.06A1.7 1.7 0 0 0 9 1.5V1.4h4v.1a1.7 1.7 0 0 0 .82 1.47l.1.06a1.7 1.7 0 0 0 1.8.2l.09-.03 2 3.46-.06.06A1.7 1.7 0 0 0 17.4 7.6v.1a1.7 1.7 0 0 0 1.1 1.56l.1.04v4l-.1.04a1.7 1.7 0 0 0-1.1 1.56z",
    help: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM9.1 9a3 3 0 0 1 5.8 1c0 2-3 2.2-3 4M12 17h.01",
    history: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 2",
    menu: "M3 6h18M3 12h18M3 18h18",
    close: "M18 6 6 18M6 6l12 12",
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
  { to: "/", label: "Dashboard", icon: "dashboard", end: true },
  { to: "/jobs", label: "Jobs & criteria", icon: "jobs" },
  { to: "/candidates", label: "Candidates", icon: "users", roles: ["recruiter", "hiring_manager"] },
  { to: "/screening", label: "Screening runs", icon: "runs" },
  { to: "/compliance", label: "Fairness & quality", icon: "shield", roles: ["recruiter", "compliance", "hiring_manager"] },
  { to: "/admin", label: "Administration", icon: "settings", roles: ["system_admin"] },
  { to: "/how-it-works", label: "How it works", icon: "help", roles: ["system_admin"] },
  { to: "/audit", label: "Audit logs", icon: "history", roles: ["system_admin"] },
];

const roleLabel = {
  recruiter: "Recruiter",
  hiring_manager: "Hiring manager",
  compliance: "HR compliance",
  system_admin: "System administrator",
};

export default function Layout({ user, onLogout, children }) {
  const assignedRoles = rolesFor(user);
  const visible = links.filter((l) =>
    !l.roles || hasAnyRole(user, l.roles) || assignedRoles.includes("system_admin")
  );
  const roleNames = assignedRoles.map((role) => roleLabel[role] || role).join(" · ");
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem("fairhire_sidebar_collapsed") === "1"; } catch { return false; }
  });
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    try { localStorage.setItem("fairhire_sidebar_collapsed", collapsed ? "1" : "0"); } catch { /* ignore */ }
  }, [collapsed]);

  const closeMobile = () => setMobileOpen(false);

  return (
    <div className={`app-shell ${collapsed ? "collapsed" : ""} ${mobileOpen ? "mobile-open" : ""}`}>
      <button className="mobile-backdrop" aria-label="Close menu" onClick={closeMobile} />
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <svg width="26" height="26" viewBox="0 0 32 32" fill="none">
              <path d="M8 24V9.5A2.5 2.5 0 0 1 10.5 7H24l-3.4 5.2H13v3.2h6.3l-3.2 5H13V24H8Z" fill="currentColor" />
              <path d="M22.5 8.2c1.7.2 3 1.5 3.2 3.2M25.9 17.2c-.2 1.7-1.5 3-3.2 3.2" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" opacity=".65" />
            </svg>
          </div>
          <div className="brand-text">
            <div className="brand-name">FairHire <span>AI</span></div>
            <div className="brand-tag">Evidence-first screening</div>
          </div>
        </div>
        <button className="sidebar-mobile-close" onClick={closeMobile}
                aria-label="Close menu" title="Close menu">
          <Icon name="close" size={18} />
        </button>

        <div className="nav-section">Workspace</div>
        <nav>
          {visible.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.end} className="nav-link"
                     onClick={closeMobile} title={collapsed ? l.label : undefined}>
              <span className="nav-icon"><Icon name={l.icon} /></span>
              <span className="nav-label">{l.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div className="demo-chip">Secure workspace</div>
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
            <button className="btn ghost small menu-toggle" onClick={() => setMobileOpen((open) => !open)}
                    aria-label={mobileOpen ? "Close menu" : "Open menu"}
                    aria-expanded={mobileOpen}>
              <Icon name="menu" size={18} />
            </button>
            <span className="topbar-note">
              AI assists. A person records every shortlist, interview, hold or reject decision.
            </span>
          </div>
          <span className="role-pill">{roleNames}</span>
        </div>
        {children}
      </main>
    </div>
  );
}
