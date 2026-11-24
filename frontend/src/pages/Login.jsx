import React, { useEffect, useState } from "react";
import { api, setSession } from "../api.js";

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
          <div className="brand-mark large">RL</div>
          <h1>RecruitLens</h1>
        </div>
        <p className="login-tag">Evidence-first, responsible recruitment intelligence.</p>
        <ul className="hero-points">
          <li>Retrieves the top-3 resume chunks for every approved criterion.</li>
          <li>Explains each status with a real citation, page and chunk id.</li>
          <li>Masks PII, excludes protected attributes and blocks unsupported claims.</li>
          <li>Pauses for an authorised human reviewer before any final report.</li>
        </ul>
        <div className="demo-warning">
          Demonstration environment · synthetic resumes only · demo login has no password and is
          not production authentication.
        </div>
      </div>
      <div className="login-card">
        <h2>Choose a demo identity</h2>
        <p className="muted">The backend issues the token and enforces every role permission.</p>
        {error && <div className="alert error">{error}</div>}
        <div className="demo-users">
          {users.map((u) => (
            <button key={u.email} className="demo-user" onClick={() => login(u.email)} disabled={!!busy}>
              <span className={`avatar role-${u.role}`}>{u.name.slice(0, 1)}</span>
              <span className="demo-user-text">
                <strong>{u.name}</strong>
                <small>{u.role.replace("_", " ")} · {u.email}</small>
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
