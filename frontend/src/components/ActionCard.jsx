import React, { useEffect, useState } from "react";
import { api } from "../api.js";

const HR_KIND = {
  interview: "schedule_interview",
  shortlist: "contact_candidate",
  selected: "send_offer",
  reject: "contact_candidate",
  hold: "contact_candidate",
};

export default function ActionCard({ screeningId, candidate, recipient, decision, onClose, onDone }) {
  const [draft, setDraft] = useState(null);
  const [form, setForm] = useState({ recipient: recipient || "", subject: "", body: "" });
  const [slot, setSlot] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [handoff, setHandoff] = useState({ open: false, note: "" });

  useEffect(() => {
    let active = true;
    setDraft(null);
    setError("");
    api(`/screenings/${screeningId}/communication/draft`, {
      method: "POST",
      body: { recipient: recipient || "", note: "" },
    })
      .then((data) => {
        if (!active) return;
        setDraft(data);
        setForm({ recipient: data.recipient, subject: data.subject, body: data.body });
        setSlot(data.calendar?.start ? data.calendar.start.slice(0, 16) : "");
      })
      .catch((e) => active && setError(e.message));
    return () => { active = false; };
  }, [screeningId, recipient]);

  const downloadCalendar = () => {
    if (!draft?.calendar?.ics) return;
    const blob = new Blob([draft.calendar.ics], { type: "text/calendar" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `fairhire-interview-${screeningId}.ics`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const send = async () => {
    if (!confirmed) return;
    setBusy("send"); setError(""); setNotice("");
    try {
      const result = await api(`/screenings/${screeningId}/communication/send`, {
        method: "POST",
        body: {
          recipient: form.recipient.trim(),
          subject: form.subject.trim(),
          body: form.body,
          confirmed: true,
        },
      });
      setNotice(
        result.delivery_mode === "simulated"
          ? "Recorded in the local outbox as simulated sent. No e-mail left the application."
          : `Message sent through ${result.delivery_mode}.`
      );
      if (onDone) onDone(result);
    } catch (e) { setError(e.message); }
    finally { setBusy(""); }
  };

  const handToHr = async () => {
    setBusy("hr"); setError(""); setNotice("");
    try {
      await api(`/screenings/${screeningId}/delegate-to-hr`, {
        method: "POST",
        body: {
          kind: HR_KIND[decision] || "other",
          message: handoff.note.trim() || `Please follow up with ${candidate} after the ${decision} decision.`,
          priority: ["interview", "selected"].includes(decision) ? "high" : "normal",
        },
      });
      setNotice("Handed to HR Operations. It now appears as a highlighted task on the HR dashboard.");
      setHandoff({ open: false, note: "" });
      if (onDone) onDone(null);
    } catch (e) { setError(e.message); }
    finally { setBusy(""); }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Candidate action card">
      <div className="modal action-card">
        <div className="modal-head">
          <div>
            <div className="eyebrow">Suggest → Confirm → Execute</div>
            <h2>Candidate action card · {candidate}</h2>
            <p className="muted small mb-0">
              Everything below is editable. Nothing is sent until you confirm this one action.
            </p>
          </div>
          <button className="btn ghost small" onClick={onClose} aria-label="Close action card">✕</button>
        </div>

        {error && <div className="alert error">{error}</div>}
        {notice && <div className="alert success">{notice}</div>}
        {!draft && !error && <div className="empty">Preparing the editable draft…</div>}

        {draft && (
          <>
            <div className="action-meta">
              <span className={`badge ${decision === "reject" ? "slate" : decision === "selected" ? "green" : "blue"}`}>
                Decision: {decision}
              </span>
              <span className="badge amber">Draft source: {draft.source === "ai" ? "AI-assisted" : "template"}</span>
              <span className="muted small">Audit rationale: {draft.rationale || "—"}</span>
            </div>

            <div className="grid-2">
              <label>Candidate e-mail
                <input value={form.recipient} onChange={(e) => setForm({ ...form, recipient: e.target.value })} />
              </label>
              <label>Subject
                <input value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })} />
              </label>
            </div>
            <label>Message (edit freely)
              <textarea rows={9} value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} />
            </label>

            {draft.calendar && (
              <div className="calendar-card">
                <div>
                  <strong>Interview calendar slot</strong>
                  <p className="muted small mb-0">
                    Download the invite and attach it to the e-mail after agreeing the exact time.
                  </p>
                </div>
                <div className="row">
                  <input type="datetime-local" value={slot} onChange={(e) => setSlot(e.target.value)} />
                  <button className="btn ghost small" onClick={downloadCalendar}>Download .ics</button>
                </div>
              </div>
            )}

            <label className="check-line">
              <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
              <span>I reviewed this message and confirm this one action.</span>
            </label>

            <div className="row action-buttons">
              <button className="btn" disabled={!confirmed || busy !== ""} onClick={send}>
                {busy === "send" ? "Sending…" : "Confirm & send e-mail"}
              </button>
              <button className="btn ghost" disabled={busy !== ""} onClick={() => setHandoff({ ...handoff, open: !handoff.open })}>
                Hand to HR Operations
              </button>
              <button className="btn ghost" disabled={busy !== ""} onClick={onClose}>Keep as draft</button>
            </div>
            <p className="muted small mb-0">
              Delivery is simulated unless a mail provider is configured; every message is stored in
              the audit trail and in the outbox.
            </p>

            {handoff.open && (
              <div className="handoff-box">
                <label>What should HR do?
                  <textarea rows={2} value={handoff.note}
                            onChange={(e) => setHandoff({ ...handoff, note: e.target.value })}
                            placeholder="e.g. Agree an interview slot and send the invitation." />
                </label>
                <div className="row">
                  <button className="btn small" disabled={busy !== ""} onClick={handToHr}>
                    {busy === "hr" ? "Assigning…" : "Assign to HR Operations"}
                  </button>
                  <span className="muted small">HR sees this as a highlighted notification.</span>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
