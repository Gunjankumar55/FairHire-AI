import React, { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api.js";
import ActionCard from "../components/ActionCard.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { canRecordDecision, hasAnyRole } from "../utils/access.js";

const COLUMNS = [
  { key: "screened", label: "Screened", hint: "Screening in progress or awaiting review" },
  { key: "human_approved", label: "Shortlisted", hint: "Recruiter shortlisted the candidate" },
  { key: "interview_scheduled", label: "Interview scheduled", hint: "HR receives a scheduling task" },
  { key: "offer", label: "Selected", hint: "Recruiter selection · HR prepares the offer" },
  { key: "rejected", label: "Rejected", hint: "Respectful close-out" },
  { key: "on_hold", label: "On hold", hint: "Waiting for a decision" },
];

function columnFor(candidate) {
  if (candidate.decision === "reject") return "rejected";
  if (candidate.decision === "hold") return "on_hold";
  if (candidate.application_status === "selected" || candidate.application_status === "onboarding") return "offer";
  if (candidate.decision === "selected") return "offer";
  if (candidate.application_status === "interview" || candidate.decision === "interview") return "interview_scheduled";
  if (candidate.decision === "shortlist" || candidate.application_status === "shortlisted") return "human_approved";
  return "screened";
}

export default function PipelineBoard({ user }) {
  const { id } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [dragging, setDragging] = useState(null);
  const [pending, setPending] = useState(null);
  const [rationale, setRationale] = useState("");
  const [busy, setBusy] = useState("");
  const [actionCard, setActionCard] = useState(null);
  const canMove = hasAnyRole(user, ["recruiter"]);

  const load = () =>
    api(`/jobs/${id}/pipeline`).then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [id]);

  const grouped = useMemo(() => {
    const groups = Object.fromEntries(COLUMNS.map((column) => [column.key, []]));
    (data?.candidates || []).forEach((candidate) => {
      groups[columnFor(candidate)].push(candidate);
    });
    return groups;
  }, [data]);

  const beginMove = (candidate, column) => {
    if (columnFor(candidate) === column) return;
    setError(""); setNotice("");
    setPending({ candidate, column });
    setRationale("");
  };

  const confirmMove = async () => {
    if (!pending) return;
    setBusy("move"); setError(""); setNotice("");
    try {
      const result = await api(`/screenings/${pending.candidate.screening_id}/board-move`, {
        method: "POST",
        body: { column: pending.column, rationale: rationale.trim() },
      });
      setNotice(
        `Moved to ${COLUMNS.find((c) => c.key === pending.column)?.label}. ` +
        "Workflow state and HR status updated."
      );
      setPending(null);
      await load();
      if (pending.column !== "screened") {
        setActionCard({
          screeningId: pending.candidate.screening_id,
          candidate: pending.candidate.candidate_label || pending.candidate.candidate_reference,
          recipient: result.screening?.candidate_email || pending.candidate.candidate_email || "",
          decision: result.screening?.human_decision?.final_decision || pending.candidate.decision,
        });
      }
    } catch (e) { setError(e.message); }
    finally { setBusy(""); }
  };

  if (!data) return <div className="panel empty">{error || "Loading pipeline board…"}</div>;

  return (
    <div>
      <div className="row small" style={{ marginBottom: 10 }}>
        <Link to={`/jobs/${id}`}>← Standard pipeline view</Link>
      </div>
      <header className="page-head">
        <div>
          <div className="eyebrow">Drag-and-drop pipeline</div>
          <h1>{data.job.title}</h1>
          <p>
            Moving a card updates the LangGraph thread state, the HR application status and prepares
            an editable candidate draft. The recruiter stays accountable for each move.
          </p>
        </div>
        <div className="row">
          <button className="btn ghost" onClick={load}>Refresh</button>
        </div>
      </header>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}
      {!canMove && (
        <div className="alert info">
          This board is read-only for your role. Recruiters record stage changes and decisions.
        </div>
      )}

      <div className="kanban">
        {COLUMNS.map((column) => (
          <section
            className={`kanban-column ${dragging ? "dragging" : ""}`}
            key={column.key}
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault();
              if (!canMove) return;
              const candidate = data.candidates.find(
                (row) => String(row.screening_id) === String(dragging)
              );
              setDragging(null);
              if (candidate) beginMove(candidate, column.key);
            }}
          >
            <header>
              <div>
                <h2>{column.label}</h2>
                <p className="muted small mb-0">{column.hint}</p>
              </div>
              <span className="pill">{grouped[column.key].length}</span>
            </header>
            {!grouped[column.key].length && <div className="kanban-empty">Drop a candidate here</div>}
            {grouped[column.key].map((candidate) => (
              <article
                className="kanban-card"
                key={candidate.screening_id}
                draggable={canMove}
                onDragStart={() => canMove && setDragging(candidate.screening_id)}
                onDragEnd={() => setDragging(null)}
              >
                <div className="row space-between">
                  <strong>{candidate.candidate_label || candidate.candidate_reference}</strong>
                  <StatusBadge value={candidate.decision || candidate.stage} />
                </div>
                <div className="muted small">{candidate.candidate_reference}</div>
                <div className="kanban-meta">
                  <span>{candidate.evidence_coverage == null ? "—" : `${candidate.evidence_coverage}% evidence`}</span>
                  <span>{candidate.validation_flags} flags</span>
                </div>
                <div className="row">
                  <Link className="btn ghost small" to={`/screening/${candidate.screening_id}`}>Open</Link>
                  {canMove && columnFor(candidate) === "interview_scheduled" && (
                    <button className="btn small" onClick={() => beginMove(candidate, "offer")}>
                      Mark selected
                    </button>
                  )}
                  {candidate.decision && (
                    <button
                      className="btn ghost small"
                      onClick={() => setActionCard({
                        screeningId: candidate.screening_id,
                        candidate: candidate.candidate_label || candidate.candidate_reference,
                        recipient: candidate.candidate_email,
                        decision: candidate.decision,
                      })}
                    >
                      Contact
                    </button>
                  )}
                </div>
              </article>
            ))}
          </section>
        ))}
      </div>

      {pending && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Confirm board move">
          <div className="modal">
            <div className="modal-head">
              <div>
                <div className="eyebrow">Confirm stage change</div>
                <h2>{pending.candidate.candidate_label || pending.candidate.candidate_reference}</h2>
                <p className="muted small mb-0">
                  Move to <strong>{COLUMNS.find((c) => c.key === pending.column)?.label}</strong>.
                  This is an audited action and opens an editable e-mail draft.
                </p>
              </div>
              <button className="btn ghost small" onClick={() => setPending(null)}>✕</button>
            </div>
            <label>Audit rationale (used in the decision record and draft)
              <textarea rows={3} value={rationale} onChange={(e) => setRationale(e.target.value)}
                        placeholder="e.g. Strong Python evidence; invite for a backend interview." />
            </label>
            <div className="row">
              <button className="btn" disabled={busy !== ""} onClick={confirmMove}>
                {busy ? "Moving…" : "Confirm move"}
              </button>
              <button className="btn ghost" onClick={() => setPending(null)}>Cancel</button>
            </div>
          </div>
        </div>
      )}

      {actionCard && (
        <ActionCard
          screeningId={actionCard.screeningId}
          candidate={actionCard.candidate}
          recipient={actionCard.recipient}
          decision={actionCard.decision}
          canAssignToHr={canRecordDecision(user)}
          onClose={() => setActionCard(null)}
          onDone={() => { setActionCard(null); load(); }}
        />
      )}
    </div>
  );
}
