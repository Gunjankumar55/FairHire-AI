import React from "react";
import { Link } from "react-router-dom";

const steps = [
  {
    n: 1,
    title: "Intake & parsing",
    text: "A recruiter uploads a text-based PDF. PyMuPDF extracts text page by page and keeps page numbers and section headings so every later citation can point back to the source.",
  },
  {
    n: 2,
    title: "Privacy first",
    text: "PII is masked with Microsoft Presidio. Age, gender, marital status, nationality, disability and similar protected attributes are removed line-wise before anything is embedded or sent to the model.",
  },
  {
    n: 3,
    title: "Chunk & embed",
    text: "The cleaned resume is split into section-aware chunks. Each chunk is embedded with BAAI/bge-small-en-v1.5 and stored in ChromaDB, one collection per resume.",
  },
  {
    n: 4,
    title: "Retrieve top-3 per criterion",
    text: "For every approved criterion a query is built and the three closest chunks are retrieved. Chunk id, page, section and similarity are preserved as provenance.",
  },
  {
    n: 5,
    title: "Grounded assessment",
    text: "Gemini receives only the retrieved chunks and the approved criteria. It must return structured JSON with chunk ids, an exact quote and a status. It cannot use outside knowledge.",
  },
  {
    n: 6,
    title: "Responsible-AI validation",
    text: "Deterministic checks verify every cited chunk exists, every quote appears in that chunk, and no protected attribute or unsupported negative claim slipped in. Coverage is transparent arithmetic, not a probability.",
  },
  {
    n: 7,
    title: "Human review interrupt",
    text: "LangGraph pauses at a real interrupt and persists the state in SQLite. Nothing moves forward until the recruiter records a decision and a mandatory rationale.",
  },
  {
    n: 8,
    title: "Report & audit trail",
    text: "Only after the human decision does the reporting node build the final report. Every step — actor, role, action and correlation id — is written to the append-only audit log.",
  },
  {
    n: 9,
    title: "Candidate communication (human sends)",
    text: "The recruiter can prepare a short post-decision e-mail. FairHire AI never sends it: the recruiter edits it, ticks an explicit confirmation, and the message opens in their own mail client. The audit log records “prepared, not sent”.",
  },
];

const sampleRows = [
  {
    criterion: "Python",
    type: "mandatory",
    chunk: "r1_c1",
    page: "1",
    section: "skills",
    quote: "Python, FastAPI, Flask, SQL, MySQL, Git, Docker",
    similarity: "0.62",
    status: "Evidenced",
    why: "The skills section explicitly lists Python.",
  },
  {
    criterion: "REST API",
    type: "mandatory",
    chunk: "r1_c2",
    page: "1",
    section: "projects",
    quote: "Built REST APIs using Python and FastAPI with a MySQL database for CRUD operations on student records.",
    similarity: "0.71",
    status: "Evidenced",
    why: "The project directly describes building REST APIs.",
  },
  {
    criterion: "SQL",
    type: "preferred",
    chunk: "r1_c3",
    page: "1",
    section: "projects",
    quote: "Designed SQL schemas and wrote joins and indexes to speed up queries.",
    similarity: "0.66",
    status: "Evidenced",
    why: "Schema design, joins and indexes are concrete SQL evidence.",
  },
  {
    criterion: "Docker",
    type: "preferred",
    chunk: "—",
    page: "—",
    section: "—",
    quote: "No retrieved chunk mentions Docker.",
    similarity: "—",
    status: "Not Evidenced",
    why: "Recorded as missing evidence — not a claim that the candidate cannot use Docker.",
  },
];

export default function HowItWorks() {
  return (
    <div>
      <div className="how-hero">
        <div className="row space-between">
          <div>
            <div className="stat-label">Presentation walkthrough</div>
            <h1>How FairHire AI reaches a decision — with a citation at every step.</h1>
            <p>
              FairHire AI is a decision-support tool for responsible recruitment. It retrieves evidence
              from a resume, asks a language model to assess only that evidence, validates the answer,
              then stops for the recruiter. This page is the short version you can show in a demo.
            </p>
          </div>
          <div className="report-actions">
            <button className="btn ghost" onClick={() => window.print()}>Print / save PDF</button>
            <Link className="btn" to="/candidates">Try with sample resumes</Link>
          </div>
        </div>
        <div className="how-nav">
          <a href="#pipeline">The pipeline</a>
          <a href="#example">Worked example</a>
          <a href="#guardrails">Responsible AI</a>
          <a href="#evaluation">Evaluation Lab</a>
          <a href="#faq">Questions</a>
        </div>
      </div>

      <section className="panel" id="pipeline">
        <h2>The pipeline, in plain language</h2>
        <div className="how-flow">
          <span className="node">PDF resume</span><span className="arrow">→</span>
          <span className="node">Parse + remove protected data</span><span className="arrow">→</span>
          <span className="node">Chunk + embed</span><span className="arrow">→</span>
          <span className="node">Top-3 retrieval</span><span className="arrow">→</span>
          <span className="node hot">Grounded assessment</span><span className="arrow">→</span>
          <span className="node">Validation</span><span className="arrow">→</span>
          <span className="node hot">Human decision</span><span className="arrow">→</span>
          <span className="node">Report + audit</span><span className="arrow">→</span>
          <span className="node">E-mail prepared (not sent)</span>
        </div>
        <div className="step-grid">
          {steps.map((s) => (
            <article className="step-card" key={s.n}>
              <div className="step-num">{s.n}</div>
              <h3>{s.title}</h3>
              <p>{s.text}</p>
            </article>
          ))}
        </div>
        <div className="callout-note" style={{ marginTop: 16 }}>
          <strong>Why retrieval-augmented generation (RAG)?</strong> A general model can invent plausible
          experience. RAG restricts the model to a small set of resume chunks that were actually retrieved,
          and the validator checks that each quote really exists in the cited chunk. The output is
          traceable back to a page and a chunk id.
        </div>
      </section>

      <section className="panel" id="example">
        <h2>Worked example · one job, one resume</h2>
        <p className="muted">
          This is the same shape of data the app produces. The resume is the synthetic
          <span className="kbd"> candidate_a_strong.pdf</span> sample; the job is a junior backend role.
        </p>
        <div className="sample-grid">
          <div className="sample-card">
            <h3>Job profile</h3>
            <div className="muted small">Junior Python Backend Developer · criteria v1 · approved</div>
            <ul className="criteria-list" style={{ marginTop: 12 }}>
              <li><span className="dot mandatory" /><span><strong>Python</strong> · mandatory · weight 1.0<br /><span className="muted small">Build backend services in Python.</span></span></li>
              <li><span className="dot mandatory" /><span><strong>REST API</strong> · mandatory · weight 1.0<br /><span className="muted small">Design and implement HTTP APIs.</span></span></li>
              <li><span className="dot preferred" /><span><strong>SQL</strong> · preferred · weight 0.5<br /><span className="muted small">Write queries and design schemas.</span></span></li>
              <li><span className="dot preferred" /><span><strong>Docker</strong> · preferred · weight 0.5<br /><span className="muted small">Package and run services in containers.</span></span></li>
            </ul>
          </div>
          <div className="sample-card">
            <h3>Resume evidence (synthetic)</h3>
            <div className="sample-quote">
              <strong>Skills</strong><br />
              Python, FastAPI, Flask, SQL, MySQL, Git, Docker
            </div>
            <div className="sample-quote">
              <strong>Projects</strong><br />
              Built REST APIs using Python and FastAPI with a MySQL database for CRUD operations on
              student records. Deployed the application on AWS EC2 and set up a basic CI pipeline.
            </div>
            <div className="sample-quote">
              <strong>Projects</strong><br />
              Designed SQL schemas and wrote joins and indexes to speed up queries.
            </div>
            <div className="muted small">
              Protected attributes and contact details are removed/masked before retrieval. The model
              sees only this cleaned evidence.
            </div>
          </div>
        </div>

        <h3 style={{ marginTop: 22 }}>What the system produced</h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Criterion</th><th>Retrieved source</th><th>Exact quote</th><th>Similarity</th><th>Status</th></tr>
            </thead>
            <tbody>
              {sampleRows.map((r) => (
                <tr key={r.criterion}>
                  <td><strong>{r.criterion}</strong><div className="muted small">{r.type}</div></td>
                  <td className="small">
                    {r.chunk}<br />
                    <span className="muted">page {r.page} · {r.section}</span>
                  </td>
                  <td className="small">{r.quote}</td>
                  <td>{r.similarity}</td>
                  <td><span className={`badge ${r.status === "Evidenced" ? "green" : "red"}`}>{r.status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="sample-grid" style={{ marginTop: 18 }}>
          <div className="sample-card">
            <h3>Validation</h3>
            <ul className="why-list">
              <li><span className="tick">✓</span><span>Every cited chunk id exists in the retrieved set.</span></li>
              <li><span className="tick">✓</span><span>Every quoted passage appears in its cited chunk (after PII masking).</span></li>
              <li><span className="tick">✓</span><span>No protected attribute or unsupported negative claim in the explanation.</span></li>
              <li><span className="tick">✓</span><span>“Docker” is Not Evidenced — a missing-evidence finding, not a rejection.</span></li>
            </ul>
            <div className="callout-note" style={{ marginTop: 12 }}>
              Coverage = sum(weight × evidence value) / sum(weights) × 100. It is not a hiring probability.
            </div>
          </div>
          <div className="sample-card">
            <h3>Human decision</h3>
            <div className="row" style={{ marginBottom: 8 }}>
              <span className="badge blue">AI advisory: supports_progress</span>
              <span className="badge green">Human decision: Interview</span>
            </div>
            <p className="small" style={{ color: "var(--text-soft)" }}>
              “Reviewed the cited Python and REST API project evidence and the SQL schema work. Docker
              is not evidenced but is preferred, not mandatory. Moving to a technical interview.”
            </p>
            <div className="muted small">
              Recruiter: Riya Recruiter · rationale mandatory · original AI advisory preserved · audit
              event written.
            </div>
          </div>
        </div>

        <div className="callout-note" style={{ marginTop: 16 }}>
          <strong>The important part:</strong> the model did not shortlist or reject anyone. It produced
          cited evidence. A named person made the decision, and the report shows both the advisory and
          the human rationale.
        </div>
      </section>

      <section className="panel" id="guardrails">
        <h2>Responsible-AI guardrails</h2>
        <div className="two-col">
          <ul className="plain-list">
            <li><strong>Protected attributes removed before retrieval.</strong> Age, gender, marital status, nationality, disability, religion, caste and similar fields are stripped line-wise.</li>
            <li><strong>PII masked.</strong> Presidio masks e-mail, phone and similar identifiers; only category counts are stored.</li>
            <li><strong>No outside knowledge.</strong> The prompt allows only the retrieved chunks; chunk ids are validated afterwards.</li>
            <li><strong>No negative inference.</strong> Missing evidence becomes “Not Evidenced”; the system never says the candidate lacks a skill.</li>
            <li><strong>No automated decision.</strong> The LangGraph workflow pauses at human_review; a report is impossible without a recorded decision (HTTP 409).</li>
            <li><strong>Prompt injection is data, not instruction.</strong> Suspicious resume text is flagged and escalated, never obeyed.</li>
          </ul>
          <div>
            <div className="callout-note">
              <strong>Role separation is enforced by the backend, not the UI.</strong> A recruiter creates
              jobs, uploads resumes, starts runs and records the final decision. A hiring manager approves
              criteria. HR compliance reviews fairness, incidents and governance notes. The system
              administrator manages users and roles and inspects the model and policy configuration.
              Every request re-checks the token and the role in the database.
            </div>
            <div className="callout-note" style={{ marginTop: 12 }}>
              <strong>Audit visibility is role-scoped.</strong> Operational events are visible to everyone;
              final-decision events are visible to the recruiter, HR compliance and the administrator. Every row shows the
              actor, role, action, entity and who can see it.
            </div>
          </div>
        </div>
      </section>

      <section className="panel" id="evaluation">
        <h2>What is the Evaluation Lab?</h2>
        <p>
          The Evaluation Lab is a measurement page, not a feature demo. It reports results from a small
          labelled retrieval set so the team can prove the RAG layer works instead of claiming it does.
          The numbers come from <span className="kbd">docs/evaluation_results.json</span>, produced by a
          script against the sample resumes.
        </p>
        <div className="table-wrap">
          <table className="metric-table">
            <thead><tr><th>Metric</th><th>What it answers</th></tr></thead>
            <tbody>
              <tr><td>Recall@3</td><td>For each labelled criterion, did the expected resume section appear in the top-3 retrieved chunks?</td></tr>
              <tr><td>Evidence support rate</td><td>Did the assessment’s supporting text actually appear in the cited chunk?</td></tr>
              <tr><td>Citation accuracy</td><td>Were the cited chunk ids real chunks that were retrieved for that criterion?</td></tr>
              <tr><td>Missing-evidence accuracy</td><td>When a criterion had no evidence, did the system correctly mark it “Not Evidenced” instead of inventing support?</td></tr>
              <tr><td>Median latency</td><td>How long retrieval took per query on the demo machine.</td></tr>
            </tbody>
          </table>
        </div>
        <div className="callout-note" style={{ marginTop: 14 }}>
          <strong>How to talk about it:</strong> “We do not claim production accuracy from a small synthetic
          set. We show the method, the measured numbers and the failure cases. The Fairness tab records a
          counterfactual invariance check with its limitations.”
        </div>
        <div className="row" style={{ marginTop: 12 }}>
          <Link className="btn ghost" to="/evaluation">Open Evaluation Lab</Link>
        </div>
      </section>

      <section className="panel" id="faq">
        <h2>Questions judges and managers ask</h2>
        <div className="two-col">
          <div>
            <h3>Does the AI reject candidates?</h3>
            <p className="muted">No. It returns evidence statuses and an advisory code. Only the recruiter can record shortlist, interview, hold or reject, with a rationale.</p>
            <h3>What if the resume has no evidence?</h3>
            <p className="muted">The criterion is marked “Not Evidenced”. That is a statement about the retrieved resume text, not about the person.</p>
            <h3>Can criteria change after screening starts?</h3>
            <p className="muted">Editing criteria creates a new version and clears approval. Each run keeps the exact approved version it used.</p>
            <h3>Can the system e-mail a candidate?</h3>
            <p className="muted">No. It prepares a draft after the human decision, and the recruiter reviews it, confirms, and sends it from their own mail client. The audit trail says “prepared, not sent”.</p>
            <h3>Can I see the original PDF?</h3>
            <p className="muted">Yes. The “Resume PDF” tab streams the stored file through the authenticated API, so there is no public file URL. Recruiters may also add GitHub, LinkedIn or portfolio links; they are shown for manual verification and never used in scoring.</p>
          </div>
          <div>
            <h3>Why is there a pause in the workflow?</h3>
            <p className="muted">It is a real LangGraph <span className="kbd">interrupt()</span> persisted in SQLite. The run survives a backend restart and resumes only with the recruiter’s decision.</p>
            <h3>Is the demo login production authentication?</h3>
            <p className="muted">No. It is e-mail-only with an HMAC-signed bearer token for the prototype. Roles are re-read from the database on every request; production would use SSO and real identity proofing.</p>
            <h3>How do I run the demo?</h3>
            <p className="muted">Start the backend and frontend, sign in as the recruiter, create a job, approve it as the hiring manager, upload the sample resumes, then decide as the recruiter. The README has the exact commands.</p>
          </div>
        </div>
      </section>

      <section className="panel callout">
        <h2>Five-minute demo path</h2>
        <ol className="plain-list">
          <li><Link to="/jobs">Jobs &amp; criteria</Link> — show 3–5 measurable criteria and the hiring-manager approval gate.</li>
          <li><Link to="/candidates">Candidates</Link> — upload all three synthetic resumes in one go.</li>
          <li><Link to="/jobs">Job pipeline</Link> — show candidates moving through Screening → Human review → Decision, including On hold.</li>
          <li><Link to="/screening">A screening run</Link> — open “Why?” on a criterion to show the exact quote, page and chunk, then view the authenticated PDF.</li>
          <li><Link to="/audit">Audit logs</Link> — filter the role-scoped trail and export CSV, then <Link to="/compliance">Compliance</Link> and <Link to="/admin">Administration</Link>.</li>
          <li><Link to="/evaluation">Evaluation Lab</Link> — show the measured retrieval and fairness results with their limitations.</li>
        </ol>
      </section>
    </div>
  );
}
