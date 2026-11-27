import React, { useEffect, useState } from "react";
import { api, setSession } from "../api.js";

const ROLE_CAN = {
  recruiter: "Create jobs, upload resumes, run screening, and record final decisions",
  hiring_manager: "Approve criteria and review hiring recommendations",
  compliance: "Review fairness and screening quality; export your own activity",
  system_admin: "Manage users, roles, configuration, and audit visibility",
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
          <div className="brand-mark large">FH</div>
          <div>
            <h1>FairHire AI</h1>
            <p className="brand-sub">Responsible recruitment workspace</p>
          </div>
        </div>
        <p className="login-tag">Hire with clarity, evidence, and human control.</p>
        <p className="muted" style={{ maxWidth: 560 }}>
          FairHire helps teams screen resumes against approved criteria, trace every assessment to source evidence, and keep final decisions accountable.
        </p>
        <div className="hero-feature-grid">
          <div className="hero-feature"><strong>Evidence-linked</strong><span>Every status ties to resume quote, page, and source.</span></div>
          <div className="hero-feature"><strong>Role-based</strong><span>Recruiter, hiring manager, compliance, and admin access.</span></div>
          <div className="hero-feature"><strong>Responsible AI</strong><span>PII masking, protected-attribute checks, audit trail.</span></div>
          <div className="hero-feature"><strong>Human decision</strong><span>AI assists; people make the final call.</span></div>
        </div>
      </div>

      <div className="login-card login-card-modern">
        <h2>Sign in</h2>
        <p className="muted">Choose your profile to continue. Press Enter or click Sign in.</p>
        {notice && <div className="alert warn">{notice}</div>}
        {error && <div className="alert error">{error}</div>}

        <form className="stack" onSubmit={(e) => { e.preventDefault(); login(); }}>
          <label>Email / profile
            <input
              list="demo-users"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Select a profile or type email"
              autoFocus
            />
            <datalist id="demo-users">
              {users.map((u) => <option key={u.email} value={u.email}>{u.name} — {u.role.replace("_", " ")}</option>)}
            </datalist>
          </label>
          <p className="muted small mb-0">
            Demo profiles use email-only sign-in. This is a local prototype identity flow, not production authentication.
          </p>
          <button type="submit" className="btn" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>

        <div className="login-divider"><span>Quick profiles</span></div>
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
                <small>{u.role.replace("_", " ")} · {ROLE_CAN[u.role]}</small>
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
