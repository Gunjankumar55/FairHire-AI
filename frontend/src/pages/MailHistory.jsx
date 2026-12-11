import React, { useEffect, useState } from "react";
import { api, fetchBlob } from "../api.js";
import { formatIST } from "../utils/formatDate.js";

const KIND_LABEL = {
  interview_invitation: "Interview invitation",
  document_request: "Document request",
  offer: "Offer letter",
  joining_letter: "Joining letter",
  decision: "Candidate decision",
};

export default function MailHistory() {
  const [messages, setMessages] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = async () => {
    setBusy(true);
    setError("");
    try {
      setMessages(await api("/hr/outbox"));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => { load(); }, []);

  const openAttachment = async (message, download = false) => {
    setError("");
    try {
      const blob = await fetchBlob(
        `/hr/outbox/${message.id}/attachment${download ? "?download=true" : ""}`,
      );
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = message.attachment?.filename || `fairhire-offer-${message.id}.pdf`;
      if (!download) {
        a.target = "_blank";
        a.rel = "noopener";
      }
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (e) { setError(e.message); }
  };

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Mail delivery history</h1>
          <p>Review candidate and HR messages, including delivery status and saved message content.</p>
        </div>
        <button className="btn ghost" disabled={busy} onClick={load}>
          {busy ? "Refreshing…" : "Refresh"}
        </button>
      </header>

      {error && <div className="alert error">{error}</div>}
      <section className="panel outbox-panel">
        <div className="panel-head">
          <div>
            <h2>All outgoing messages</h2>
            <p className="muted small mb-0">
              Simulated records are saved but were not delivered to an external mail provider.
            </p>
          </div>
          <span className="pill">{messages.length} records</span>
        </div>
        {busy && !messages.length && <div className="empty">Loading mail history…</div>}
        {!busy && !messages.length && !error && <div className="empty">No outgoing email records yet.</div>}
        {!!messages.length && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Message</th><th>Type</th><th>Recipient</th><th>Delivery</th><th>Content</th></tr>
              </thead>
              <tbody>
                {messages.map((message) => (
                  <tr key={message.id}>
                    <td>
                      <strong>{message.subject}</strong>
                      <div className="muted small">
                        {formatIST(message.created_at)} · #{message.id} · {message.status}
                      </div>
                    </td>
                    <td className="small">{KIND_LABEL[message.kind] || message.kind}</td>
                    <td className="small">{message.recipient}</td>
                    <td>
                      <span className={`badge ${message.delivery_mode === "simulated" ? "amber" : "green"}`}>
                        {message.delivery_mode === "simulated"
                          ? "Simulated · not sent"
                          : `Sent via ${message.delivery_mode}`}
                      </span>
                    </td>
                    <td>
                      <details>
                        <summary>View message</summary>
                        <pre className="email-preview-body">{message.body}</pre>
                      </details>
                      {message.attachment && (
                        <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 6, alignItems: "center" }}>
                          <span className="badge blue">PDF</span>
                          <span className="muted small">{message.attachment.filename}</span>
                          <button className="btn ghost small" onClick={() => openAttachment(message)}>
                            Preview
                          </button>
                          <button className="btn ghost small" onClick={() => openAttachment(message, true)}>
                            Download
                          </button>
                        </div>
                      )}
                    </td>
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
