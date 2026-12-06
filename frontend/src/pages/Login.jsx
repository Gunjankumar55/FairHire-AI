import React, { useEffect, useState } from "react";
import { api, setSession } from "../api.js";

const ROLE_LABELS = {
  recruiter: "Recruiter",
  hiring_manager: "Hiring Manager",
  hr_operations: "HR Operations",
  system_admin: "Administrator",
};

export default function Login({ onLogin }) {
  const [users, setUsers] = useState([]);
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    try {
      const saved = sessionStorage.getItem("fairhire_notice");
      if (saved) {
        setNotice(saved);
        sessionStorage.removeItem("fairhire_notice");
      }
    } catch {
      /* storage unavailable */
    }
  }, []);

  useEffect(() => {
    api("/auth/demo-users")
      .then((d) => {
        const list = d.users || [];
        setUsers(list);
        setEmail((cur) => cur || list[0]?.email || "");
      })
      .catch((e) => setError(e.message || "Unable to load profiles. Is backend running on port 8000?"));
  }, []);

  const login = async (loginEmail) => {
    const value = String(loginEmail ?? email ?? "").trim().toLowerCase();
    if (!value) {
      setError("Select a profile or enter an email to sign in.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const data = await api("/auth/login", { method: "POST", body: { email: value } });
      setSession(data.token, data.user);
      onLogin({ token: data.token, user: data.user });
    } catch (e) {
      setError(e.message || "Unable to sign in. Make sure backend is running.");
    } finally {
      setBusy(false);
    }
  };

  const selected = users.find((u) => u.email === email);

  return (
    <div className="login-screen login-redesign">
      <div className="login-hero">
        <div className="login-brand">
          <img className="login-logo" src="/fairhire-logo.png" alt="FairHire AI" />
        </div>
        <p className="login-tag">Hire with clarity, evidence, and human control.</p>
      </div>

      <div className="login-card login-card-modern">
        <h2>Sign in</h2>
        <p className="muted">Select a role or enter its email.</p>
        {notice && <div className="alert warn">{notice}</div>}
        {error && <div className="alert error">{error}</div>}

        <form className="stack login-form" onSubmit={(e) => { e.preventDefault(); login(); }}>
          <label>Email / profile
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Select a profile or type email"
              autoFocus
            />
          </label>
          <label>Password
            <input
              type="password"
              placeholder="Password (not required for demo sign-in)"
              autoComplete="current-password"
            />
          </label>
          <button type="submit" className="btn" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>

        <div className="login-divider"><span>Profiles</span></div>
        <div className="demo-users compact">
          {users.map((u) => (
            <button
              key={u.email}
              type="button"
              className={`demo-user ${selected?.email === u.email ? "selected" : ""}`}
              onClick={() => { setEmail(u.email); login(u.email); }}
              disabled={busy}
              title={`Sign in as ${u.name} (${u.email})`}
              aria-label={`Sign in as ${u.name}, ${u.role.replace("_", " ")}`}
            >
              <span className={`avatar role-${u.role}`}>{u.name.slice(0, 1)}</span>
              <span className="demo-user-text">
                <strong>{u.name}</strong>
                <small>{ROLE_LABELS[u.role] || u.role.replace("_", " ")}</small>
              </span>
              <span className="demo-user-go">{busy && selected?.email === u.email ? "…" : "→"}</span>
            </button>
          ))}
          {!users.length && !error && <div className="muted">Loading profiles…</div>}
        </div>
      </div>
    </div>
  );
}
