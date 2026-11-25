import React, { useEffect, useState } from "react";
import { api, setSession } from "../api.js";

const ROLE_CAN = {
  recruiter: "Create jobs, upload resumes, start screening and record final decisions",
  hiring_manager: "Approve the criteria that will be used",
  compliance: "Review fairness, incidents, governance notes and audit exports",
  system_admin: "Manage users and roles, inspect model/policy configuration and audit",
};

export default function Login({ onLogin }) {
  const [users, setUsers] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    api("/auth/demo-users")
      .then((d) => setUsers(d.users))
      .catch((e) => setError(e.message));
  }, []);

  const login = async (email) => {
    setBusy(email);
    setError("");
    try {
      const data = await api("/auth/login", { method: "POST", body: { email } });
      setSession(data.token, data.user);
      onLogin({ token: data.token, user: data.user });
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="login-screen">
      <div className="login-hero">
        <div className="login-brand">
          <div className="brand-mark large">FH</div>
          <h1>FairHire AI</h1>
        </div>
        <p className="login-tag">
          Evidence-first screening. Every status has a citation; every decision has a human.
        </p>
        <ul className="hero-points">
          <li>Retrieves the top-3 resume chunks for each approved criterion.</li>
          <li>Shows the exact quote, page, section and chunk id behind every status.</li>
          <li>Masks PII, removes protected attributes and blocks unsupported claims.</li>
          <li>Pauses for a person to record the decision before any report can exist.</li>
        </ul>
        <div className="demo-warning">
          Demonstration environment · synthetic resumes only · demo login has no password and is not
          production authentication. The backend still enforces every role permission.
        </div>
      </div>
      <div className="login-card">
        <h2>Choose a demo identity</h2>
        <p className="muted">Each role sees the same evidence with different permissions.</p>
        {error && <div className="alert error">{error}</div>}
        <div className="demo-users">
          {users.map((u) => (
            <button key={u.email} className="demo-user" onClick={() => login(u.email)} disabled={!!busy}>
              <span className={`avatar role-${u.role}`}>{u.name.slice(0, 1)}</span>
              <span className="demo-user-text">
                <strong>{u.name}</strong>
                <small>{u.role.replace("_", " ")} · {ROLE_CAN[u.role]}</small>
                <small>{u.email}</small>
              </span>
              <span className="demo-user-go">{busy === u.email ? "…" : "→"}</span>
            </button>
          ))}
          {!users.length && !error && <div className="muted">Loading demo identities…</div>}
        </div>
      </div>
    </div>
  );
}
