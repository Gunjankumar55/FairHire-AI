import React from "react";
import { Link } from "react-router-dom";
import WorkflowMonitor from "../components/WorkflowMonitor.jsx";

const simpleSteps = [
  { title: "Set criteria", key: "Manager approval", text: "for measurable requirements." },
  { title: "Parse resume", key: "Privacy first", text: "extract text and mask personal details." },
  { title: "Retrieve evidence", key: "Top three selected", text: "from a wider, deduplicated search." },
  { title: "Assess evidence", key: "AI advisory", text: "with quotes, never a hiring decision." },
  { title: "Human review", key: "Recruiter verifies", text: "sources and validation warnings." },
  { title: "Next step", key: "Assessment or decision", text: "recorded by the recruiter." },
  { title: "Report & audit", key: "Traceable outcome", text: "with decisions and actions logged." },
];

const sampleRows = [
  {
    criterion: "Python programming",
    type: "mandatory",
    source: "projects",
    quote: "Architected a full-featured microservice in Python using FastAPI",
    similarity: "0.6532",
    status: "Evidenced",
  },
  {
    criterion: "REST API development",
    type: "mandatory",
    source: "summary",
    quote: "RESTful APIs using Python, FastAPI, and relational databases.",
    similarity: "0.6826",
    status: "Evidenced",
  },
  {
    criterion: "SQL",
    type: "mandatory",
    source: "projects",
    quote: "Formulated complex SQL analytical queries to generate monthly sales, inventory turnover, and revenue reports.",
    similarity: "0.6135",
    status: "Evidenced",
  },
  {
    criterion: "FastAPI",
    type: "preferred",
    source: "projects",
    quote: "manage patient bookings and doctor availability calendars.",
    similarity: "0.6761",
    status: "Evidenced",
  },
  {
    criterion: "Cloud deployment",
    type: "preferred",
    source: "experience",
    quote: "configured multi-stage Dockerfiles deployed to AWS EC2 instances.",
    similarity: "0.7119",
    status: "Evidenced",
  },
];

export default function HowItWorks() {
  return (
    <div className="how-page">
      <div className="how-hero">
        <div className="row space-between">
          <div>
            <div className="stat-label">How FairHire works</div>
            <h1>Simple, evidence-based hiring workflow</h1>
            <p>
              <strong>AI finds evidence.</strong> A recruiter makes and records every hiring decision.
            </p>
          </div>
          <div className="report-actions">
            <Link className="btn" to="/candidates">Try with sample resumes</Link>
          </div>
        </div>
      </div>

      <section className="panel" id="pipeline">
        <h2>The workflow at a glance</h2>
        <div className="step-grid">
          {simpleSteps.map((s, i) => (
            <article className="step-card" key={s.title}>
              <div className="step-num">{i + 1}</div>
              <h3>{s.title}</h3>
              <p><strong>{s.key}</strong> {s.text}</p>
            </article>
          ))}
        </div>
        <div className="callout-note" style={{ marginTop: 16 }}>
          <strong>Key idea:</strong> Evidence is assisted by AI; hiring decisions stay human.
        </div>
      </section>

      <section className="panel">
        <h2>Flow diagrams</h2>
        <p className="muted">From approved criteria to a human decision and audit trail.</p>
        <div className="diagram-grid">
          <figure className="diagram-card">
            <img src="/diagrams/flow-1.png" alt="FairHire end-to-end workflow diagram" loading="lazy" />
            <figcaption>Workflow: criteria → evidence → assessment → human decision.</figcaption>
          </figure>
          <figure className="diagram-card">
            <img src="/diagrams/flow-2.png" alt="FairHire responsible AI and governance flow diagram" loading="lazy" />
            <figcaption>Safeguards: privacy, validation, human control, and audit.</figcaption>
          </figure>
        </div>
      </section>

      <section className="panel" id="example">
        <h2>Worked example: from resume to human decision</h2>
        <p className="muted">
          Synthetic example: approved requirements are checked against cited resume excerpts. Similarity is a retrieval hint, not proof.
        </p>
        <div className="sample-grid">
          <div className="sample-card">
            <h3>Job profile</h3>
            <div className="muted small">Junior Python Backend Developer · criteria v1 · approved</div>
            <ul className="criteria-list" style={{ marginTop: 12 }}>
              <li><span className="dot mandatory" /><span><strong>Python programming</strong> · mandatory · weight 1.0<br /><span className="muted small">Build backend services in Python.</span></span></li>
              <li><span className="dot mandatory" /><span><strong>REST API development</strong> · mandatory · weight 1.0<br /><span className="muted small">Design and implement HTTP APIs.</span></span></li>
              <li><span className="dot mandatory" /><span><strong>SQL</strong> · mandatory · weight 1.0<br /><span className="muted small">Write queries and design schemas.</span></span></li>
              <li><span className="dot preferred" /><span><strong>FastAPI</strong> · preferred · weight 0.5<br /><span className="muted small">Use FastAPI to build services.</span></span></li>
              <li><span className="dot preferred" /><span><strong>Cloud deployment</strong> · preferred · weight 0.5<br /><span className="muted small">Deploy applications to a cloud environment.</span></span></li>
            </ul>
          </div>
          <div className="sample-card">
            <h3>Resume evidence (synthetic)</h3>
            <div className="sample-quote">
              <strong>Summary</strong><br />
              Dedicated Backend Engineer with over 2 years of experience designing and implementing scalable web services, microservices, and RESTful APIs using Python, FastAPI, and relational databases.
            </div>
            <div className="sample-quote">
              <strong>Project</strong><br />
              Architected a full-featured microservice in Python using FastAPI and SQLite/PostgreSQL to manage patient bookings and doctor availability calendars.
            </div>
            <div className="sample-quote">
              <strong>Experience</strong><br />
              Orchestrated Docker container builds and configured multi-stage Dockerfiles deployed to AWS EC2 instances with automated health checks and Nginx reverse proxy.
            </div>
            <div className="muted small">
              Personal details are masked and protected attributes are excluded before the assessment.
            </div>
          </div>
        </div>

        <h3 className="worked-example-title">What the system produced — step by step</h3>
        <div className="worked-step-grid">
          <article className="worked-step">
            <div className="worked-step-number">1</div>
            <div><h4>Criteria approved</h4><p><strong>Manager</strong> locks five requirements.</p></div>
          </article>
          <article className="worked-step">
            <div className="worked-step-number">2</div>
            <div><h4>Evidence retrieved</h4><p>RAG searches broadly, then selects the <strong>top three unique</strong> passages.</p></div>
          </article>
          <article className="worked-step">
            <div className="worked-step-number">3</div>
            <div><h4>Assessment generated</h4><p>AI cites a quote; <strong>similarity is not proof.</strong></p></div>
          </article>
          <article className="worked-step">
            <div className="worked-step-number">4</div>
            <div><h4>Sources validated</h4><p>Quotes are checked; coverage is <strong>not a hiring score.</strong></p></div>
          </article>
          <article className="worked-step">
            <div className="worked-step-number">5</div>
            <div><h4>Recruiter decides</h4><p>Human reviews sources and records a <strong>reason.</strong></p></div>
          </article>
        </div>

        <div className="table-wrap worked-example-table">
          <table>
            <thead>
              <tr>
                <th>Approved criterion</th>
                <th>Resume evidence</th>
              </tr>
            </thead>
            <tbody>
              {sampleRows.map((r) => (
                <tr key={r.criterion}>
                  <td>
                    <strong>{r.criterion}</strong>
                    <div className="muted small">{r.type}</div>
                    <span className="badge green">{r.status}</span>
                  </td>
                  <td className="worked-quote">
                    “{r.quote}”
                    <div className="muted small">Source: {r.source} · Similarity: {r.similarity}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted small worked-footnote">
          *Top similarity is the nearest retrieval score from the evaluation; it is not a probability or candidate score.
        </p>

        <h3 className="worked-example-title">Coverage example: mandatory and preferred criteria</h3>
        <p className="muted small">
          Python (mandatory, weight 1), REST API (mandatory, weight 1), SQL (preferred, weight 0.5).
          Evidenced = 1, Partially Evidenced = 0.5, Not Evidenced = 0.
        </p>
        <div className="sample-grid">
          <div className="sample-card">
            <h4>Example A · mandatory gap</h4>
            <p><strong>Python:</strong> Evidenced · <strong>REST API:</strong> Not Evidenced · <strong>SQL:</strong> Evidenced</p>
            <p><strong>Overall:</strong> 60% · <strong>Mandatory:</strong> 50% · <strong>Preferred:</strong> 100%</p>
            <p className="muted small mb-0">Warning: REST API has no supporting evidence. This does not claim the person cannot do it.</p>
          </div>
          <div className="sample-card">
            <h4>Example B · mandatory evidence present</h4>
            <p><strong>Python:</strong> Evidenced · <strong>REST API:</strong> Evidenced · <strong>SQL:</strong> Partially Evidenced</p>
            <p><strong>Overall:</strong> 90% · <strong>Mandatory:</strong> 100% · <strong>Preferred:</strong> 50%</p>
            <p className="muted small mb-0">Warning: SQL evidence is partial. A reviewer checks the cited quote before deciding.</p>
          </div>
        </div>
        <p className="muted small">Coverage is weighted evidence accounting, not a candidate score, ranking, or hiring probability.</p>

        <div className="worked-summary-grid">
          <div className="worked-summary-card">
            <span className="stat-label">Evidence coverage</span>
            <strong className="worked-metric-value">100%</strong>
            <p>5 of 5 criteria have supporting evidence in this example. Coverage summarizes evidence only; it does not rank people.</p>
          </div>
          <div className="sample-card">
            <h3>Step 4 · Validation</h3>
            <ul className="why-list">
              <li><span className="tick">✓</span><span><strong>Source exists</strong> in retrieved text.</span></li>
              <li><span className="tick">✓</span><span><strong>Quote matches</strong> after privacy masking.</span></li>
              <li><span className="tick">✓</span><span>No unsupported claim or sensitive trait.</span></li>
            </ul>
          </div>
          <div className="sample-card">
            <h3>Step 5 · Human decision</h3>
            <div className="row" style={{ marginBottom: 8 }}>
              <span className="badge blue">AI advisory: supports_progress</span>
              <span className="badge green">Human decision: Interview</span>
            </div>
            <p className="small" style={{ color: "var(--text-soft)" }}>
              “I reviewed the cited evidence and am moving the candidate to a technical interview.”
            </p>
            <div className="muted small">
              <strong>Recruiter rationale</strong> is recorded separately from the AI advisory.
            </div>
          </div>
        </div>

        <div className="callout-note worked-edge-case">
          <strong>Not Evidenced:</strong> A REST API query retrieved a 0.6619 similarity match but no supporting quote.
          It describes the <strong>resume evidence</strong>, not the candidate’s ability.
        </div>

        <div className="callout-note" style={{ marginTop: 16 }}>
          <strong>Human control:</strong> Only an authorized recruiter records the final decision.
        </div>
      </section>

      <section className="panel" id="guardrails">
        <h2>Responsible-AI guardrails</h2>
        <div className="two-col">
          <ul className="plain-list">
            <li><strong>Privacy:</strong> Personal and protected details are excluded or masked.</li>
            <li><strong>Evidence only:</strong> Findings must cite retrieved resume text.</li>
            <li><strong>No negative inference:</strong> Missing evidence is not a claim about ability.</li>
            <li><strong>Human control:</strong> A recruiter records the final decision and rationale.</li>
            <li><strong>Prompt safety:</strong> Resume instructions are treated as untrusted data.</li>
            <li><strong>Audit:</strong> Key actions and decisions are logged.</li>
          </ul>
          <div>
            <div className="callout-note">
              <strong>Role gates:</strong> Hiring managers approve criteria; recruiters review evidence and decide; HR Operations reviews incidents and governance; system admins manage roles and access.
            </div>
            <div className="callout-note" style={{ marginTop: 12 }}>
              <strong>Audit trail:</strong> Each key event records its actor, action, and visibility.
            </div>
          </div>
        </div>
      </section>

      <WorkflowMonitor />

      <section className="panel">
        <h2>Why this is easy to trust</h2>
        <div className="hero-feature-grid" style={{ maxWidth: "none", marginTop: 0 }}>
          <div className="hero-feature"><strong>Traceable</strong><span>Open each quote and source.</span></div>
          <div className="hero-feature"><strong>Fair by design</strong><span>No unsupported negative claims.</span></div>
          <div className="hero-feature"><strong>Human-in-control</strong><span>Recruiter owns the decision.</span></div>
          <div className="hero-feature"><strong>Audit-ready</strong><span>Actions and decisions are logged.</span></div>
        </div>
      </section>

      <section className="panel thank-you-panel">
        <h2>Thank you</h2>
        <p><strong>FairHire keeps hiring human</strong> by making resume evidence clearer, safer, and easier to review.</p>
      </section>
    </div>
  );
}
