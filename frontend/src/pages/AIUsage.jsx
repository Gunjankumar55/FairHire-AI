import React, { useEffect, useState } from "react";
import { api } from "../api.js";

const formatTokens = (value) => new Intl.NumberFormat().format(value || 0);

const GEMINI_RATE_LIMIT_SNAPSHOT = [
  {
    model: "Gemini 3.5 Flash Lite",
    rpm: "10 / 15",
    tpm: "23.14K / 250K",
    rpd: "58 / 500",
  },
  {
    model: "Gemini 3.1 Flash Lite",
    rpm: "1 / 15",
    tpm: "2.42K / 250K",
    rpd: "3 / 500",
  },
];

function UsagePeriod({ title, period }) {
  const used = period.total_tokens || 0;
  const limit = period.limit || 0;
  const percent = limit ? (used / limit) * 100 : null;
  const remaining = limit ? Math.max(limit - used, 0) : 0;
  const overBy = limit ? Math.max(used - limit, 0) : 0;

  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <div className="stat-label">{title}</div>
          <strong className="coverage-value">{formatTokens(used)} tokens used</strong>
        </div>
        {limit > 0 && (
          <span className={`badge ${overBy ? "red" : "blue"}`}>
            {percent.toFixed(1)}% of limit
          </span>
        )}
      </div>

      {limit > 0 ? (
        <>
          <div
            className="progress-line"
            role="meter"
            aria-label={`${title} token usage`}
            aria-valuemin={0}
            aria-valuemax={limit}
            aria-valuenow={Math.min(used, limit)}
            aria-valuetext={`${formatTokens(used)} of ${formatTokens(limit)} tokens used`}
          >
            <div
              style={{
                width: `${Math.min(percent, 100)}%`,
                background: overBy ? "var(--red)" : undefined,
              }}
            />
          </div>
          <p className="small" style={{ marginBottom: 4 }}>
            {formatTokens(used)} used out of {formatTokens(limit)} tokens
          </p>
          {overBy > 0 ? (
            <p className="alert warn small">Over the warning limit by {formatTokens(overBy)} tokens.</p>
          ) : (
            <p className="muted small">{formatTokens(remaining)} tokens remaining before the warning limit.</p>
          )}
        </>
      ) : (
        <p className="muted small">No warning limit set. Configure one below to see usage out of a limit.</p>
      )}

      <div className="muted small">
        {formatTokens(period.input_tokens)} input · {formatTokens(period.output_tokens)} output ·{" "}
        {formatTokens(period.requests)} provider-reported calls
      </div>
    </section>
  );
}

export default function AIUsage() {
  const [usage, setUsage] = useState(null);
  const [model, setModel] = useState(null);
  const [limits, setLimits] = useState({ daily_token_limit: 0, monthly_token_limit: 0 });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = async () => {
    try {
      const [result, overview] = await Promise.all([
        api("/admin/llm-usage"),
        api("/admin/overview"),
      ]);
      setUsage(result);
      setLimits(result.limits);
      setModel(overview.model_configuration);
      setError("");
    } catch (e) {
      setError(e.message);
    }
  };

  useEffect(() => { load(); }, []);

  const saveLimits = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await api("/admin/llm-usage/limits", { method: "PUT", body: limits });
      setUsage(result);
      setLimits(result.limits);
      setNotice("Daily and monthly warning limits saved.");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  if (!usage && error) return <div className="panel empty">{error}</div>;
  if (!usage) return <div className="panel empty">Loading AI token usage…</div>;

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>AI token usage</h1>
          <p>Track provider-reported model tokens against your workspace warning limits.</p>
        </div>
        <span className="pill">Reset timezone: {usage.timezone}</span>
      </header>

      {error && <div className="alert error" role="alert">{error}</div>}
      {notice && <div className="alert success" role="status">{notice}</div>}
      {(usage.daily.limit_reached || usage.monthly.limit_reached) && (
        <div className="alert warn" role="status">
          A warning limit has been reached or exceeded. This is a workspace alert only; it does not block screenings.
        </div>
      )}

      <div className="two-col">
        <UsagePeriod title="Today" period={usage.daily} />
        <UsagePeriod title="This month" period={usage.monthly} />
      </div>

      {model && (
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>AI model configuration</h2>
              <p className="muted small mb-0">
                The primary model is tried first, followed by configured model fallbacks when enabled.
              </p>
            </div>
            <span className={`badge ${model.llm_fallback_on_error ? "green" : "slate"}`}>
              Fallback {model.llm_fallback_on_error ? "enabled" : "disabled"}
            </span>
          </div>
          <div className="two-col">
            <div className="panel tight">
              <div className="stat-label">Primary model</div>
              <strong>{model.llm_model}</strong>
              <div className="muted small">Provider: {model.llm_provider}</div>
            </div>
            {(model.llm_fallback_models || []).map((fallbackModel, index) => (
              <div className="panel tight" key={fallbackModel}>
                <div className="stat-label">Fallback model {index + 1}</div>
                <strong>{fallbackModel}</strong>
                <div className="muted small">Tried if the primary model is unavailable.</div>
              </div>
            ))}
            {model.backup_llm_model && model.backup_llm_model !== "not configured" && (
              <div className="panel tight">
                <div className="stat-label">Backup provider model</div>
                <strong>{model.backup_llm_model}</strong>
                <div className="muted small">Provider: {model.backup_llm_provider}</div>
              </div>
            )}
          </div>
          <div className="alert warn small" role="note" style={{ marginTop: 14 }}>
            If the configured models cannot complete an assessment, the workflow uses its local fallback
            when enabled. If assessment still cannot be completed, it is routed to an authorized reviewer
            for a manual decision.
          </div>
        </section>
      )}

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Gemini API rate-limit snapshot</h2>
            <p className="muted small mb-0">
              AI Studio Free tier · peak usage / limit over the 28-day period in your screenshot.
            </p>
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Model</th>
                <th>Peak RPM / limit</th>
                <th>Peak TPM / limit</th>
                <th>Peak RPD / limit</th>
              </tr>
            </thead>
            <tbody>
              {GEMINI_RATE_LIMIT_SNAPSHOT.map((row) => (
                <tr key={row.model}>
                  <th scope="row">{row.model}</th>
                  <td>{row.rpm}</td>
                  <td>{row.tpm}</td>
                  <td>{row.rpd}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted small mb-0" style={{ marginTop: 12 }}>
          RPM = requests per minute, TPM = input tokens per minute, and RPD = requests per day.
          These are screenshot values, not a live Google quota feed; Google may change project limits.
          Check AI Studio for the current quota. No monthly token cap is shown here.
        </p>
      </section>

      <section className="panel">
        <h2>Workspace warning limits</h2>
        <p className="muted small">
          These are limits you set for monitoring usage, not your AI provider’s account quota or billing limit.
          Set 0 to leave a period without a warning threshold. Reaching a limit never blocks a screening.
        </p>
        <form className="grid-2" onSubmit={saveLimits}>
          <label>Daily warning limit (tokens)
            <input
              type="number"
              min="0"
              max="1000000000000"
              step="1"
              value={limits.daily_token_limit}
              onChange={(event) => setLimits((current) => ({
                ...current,
                daily_token_limit: Number(event.target.value),
              }))}
            />
          </label>
          <label>Monthly warning limit (tokens)
            <input
              type="number"
              min="0"
              max="1000000000000"
              step="1"
              value={limits.monthly_token_limit}
              onChange={(event) => setLimits((current) => ({
                ...current,
                monthly_token_limit: Number(event.target.value),
              }))}
            />
          </label>
          <div className="row" style={{ justifyContent: "flex-end", alignItems: "end" }}>
            <button className="btn" type="submit" disabled={busy}>
              {busy ? "Saving…" : "Save warning limits"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
