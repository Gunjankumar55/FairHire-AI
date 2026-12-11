# FairHire AI — Complete Project Guide (Presentation Study Notes)

FairHire AI is a **Responsible Recruitment Screening Assistant**. It reads a resume, retrieves the
smallest set of relevant evidence for each approved job criterion, asks an LLM to describe that
evidence, validates the answer deterministically, and then **stops and waits for a human decision**.
It never shortlists, rejects, interviews or hires on its own.

This document explains what the system does, how the code is organised, why each design choice was
made, and how to present it. It is written to be studied before a demo.

---

## 1. One-paragraph summary (elevator pitch)

Recruiters receive far more resumes than they can review carefully. FairHire AI turns each resume
into section-aware, page-traceable chunks, embeds them locally with `BAAI/bge-small-en-v1.5`, and
retrieves the best three pieces of evidence for every approved criterion. Gemini then writes an
evidence-grounded assessment in three honest states — **Evidenced / Partially Evidenced / Not
Evidenced** — with quotes. A deterministic Responsible-AI layer removes PII and protected attributes,
rejects unsupported claims, and checks every citation. A six-node LangGraph workflow pauses at a real
`interrupt()` and stores its state in SQLite. A recruiter inspects the evidence and records the final
decision with a rationale. Only then can a report exist. Email is prepared, never sent.

**Key sentence for judges:** _“The AI assembles evidence and explains it; the human decides, and the
system makes that boundary impossible to bypass.”_

---

## 2. Problem, users and boundaries

### Problem

- Manual screening is slow and inconsistent.
- Generic LLM screening invents claims, hides its sources, and can encode bias.
- Recruiters need speed; organisations need auditability and human accountability.

### Users and what they can do

| Role                                    | Main abilities                                                                                                                 | Cannot                                               |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------- |
| Recruiter                               | Create/edit jobs, upload resumes, run screening, record the final decision, prepare email | Approve criteria, change permissions, approve own criteria |
| Hiring manager                          | Approve criteria, view every job pipeline                                                                                      | Record candidate decisions                           |
| HR Operations                           | Coordinate interviews, documents, offers and onboarding; review screening incidents and governance notes                  | Record candidate decisions or approve criteria       |
| System administrator                    | Manage per-user resource permissions, browse/export/clear the full audit history                                                | Automatically bypass the decision gate               |

Only system administrators can browse the full audit history. Other roles can export a CSV containing
only their own actions from the Dashboard.

Only a **recruiter** can record the final decision, and the backend enforces this — hiding a button in
the UI is not the control.

### What FairHire deliberately does not do

- It does not rank the full candidate pool or produce a hiring probability; pairwise comparison highlights a saved-evidence pick.
- It does not make or recommend “hire/reject”.
- Candidate messages are sent only after explicit confirmation through configured Gmail SMTP. Incoming replies are not synced into FairHire.
- It does not use GitHub/LinkedIn/LeetCode/portfolio links in scoring.
- It does not treat missing evidence as a negative claim about the candidate.

---

## 3. Technology stack and why

| Layer            | Choice                                        | Reason                                                    |
| ---------------- | --------------------------------------------- | --------------------------------------------------------- |
| Frontend         | React + Vite + plain CSS                      | Fast, small, no UI framework lock-in; readable for a demo |
| Backend          | Python 3.12 + FastAPI                         | Typed request/response models, automatic OpenAPI docs     |
| Database         | SQLite + SQLAlchemy `create_all`              | Zero-install demo; additive migrations keep old data      |
| PDF              | PyMuPDF                                       | Page-accurate extraction (needed for provenance)          |
| Embeddings       | `BAAI/bge-small-en-v1.5`                      | Local, CPU-friendly, strong short-text retrieval          |
| Vector store     | ChromaDB, one collection per resume           | Simple isolation and deletion                             |
| Workflow         | LangGraph + SQLite checkpointer               | Real pause/resume with human `interrupt()`                |
| LLM              | Google Gemini, configurable model + fallbacks | Evidence writing only; never the decision                 |
| PII              | Microsoft Presidio (regex fallback)           | Detection/masking before model calls and logs             |
| Tests            | pytest + Node test runner                     | Deterministic backend and frontend utility tests          |
| API verification | Postman collection                            | Reviewers can exercise the endpoints directly             |

The LLM key never reaches the browser. React talks only to FastAPI.

---

## 4. Folder structure

```
Responsible_Recruitment_Screening_Assistant/
├─ backend/
│  ├─ app/
│  │  ├─ main.py                 FastAPI app, CORS, routers, startup seeding
│  │  ├─ api/                    HTTP layer
│  │  │  ├─ auth.py              demo login, current user, demo identities
│  │  │  ├─ jobs.py              jobs, criteria, versioning, approval gate
│  │  │  ├─ resumes.py           upload, batch upload, authenticated PDF, links
│  │  │  ├─ rag.py               index, chunks, evidence explorer
│  │  │  ├─ screenings.py        run, review, report, assessment, email, pipeline,
│  │  │  │                       audit logs (list/export/delete), dashboard
│  │  │  ├─ compliance.py        governance and incident APIs used by HR
│  │  │  ├─ admin.py             users/roles, configuration overview
│  │  │  └─ labs.py              evaluation + fairness result readers
│  │  ├─ core/
│  │  │  ├─ config.py            env-driven settings
│  │  │  ├─ security.py          HMAC bearer tokens, resource permissions
│  │  │  └─ errors.py            structured HTTP errors
│  │  ├─ database/
│  │  │  ├─ models.py            SQLAlchemy entities
│  │  │  └─ connection.py        engine, session, seeding, additive migration
│  │  ├─ graph/
│  │  │  ├─ state.py             ScreeningState
│  │  │  ├─ nodes.py             six workflow nodes
│  │  │  ├─ routing.py           conditional edges and failure policy
│  │  │  └─ workflow.py          graph assembly + SQLite checkpointer
│  │  ├─ responsible_ai/
│  │  │  ├─ pii.py               Presidio masking (category + count only)
│  │  │  ├─ protected.py         protected/proxy attribute removal
│  │  │  ├─ content_safety.py    prompt-injection detection
│  │  │  ├─ criteria_policy.py   discriminatory/vague criterion screen
│  │  │  └─ validation.py        citation, schema, evidence and phrasing checks
│  │  └─ services/
│  │     ├─ pdf_parser.py        pages + sections
│  │     ├─ chunking.py          section-aware chunks with page metadata
│  │     ├─ embeddings.py        BGE wrapper
│  │     ├─ vector_store.py      Chroma per-resume collections
│  │     ├─ rag_pipeline.py      chunk → embed → SQL + Chroma
│  │     ├─ retrieval.py         candidate pool → dedupe → diverse top-3
│  │     ├─ assessment.py        Gemini client, model fallbacks, fake client
│  │     ├─ scoring.py           evidence coverage + advisory text
│  │     ├─ links.py             GitHub/LinkedIn/LeetCode/portfolio extraction
│  │     ├─ candidate_names.py   resume-text name inference
│  │     └─ audit.py             audit writer
│  └─ tests/                     pytest suite (174 passing, 1 integration deselected)
├─ frontend/
│  └─ src/
│     ├─ App.jsx                 session + routes
│     ├─ api.js                  fetch wrapper, token storage, blob download
│     ├─ components/             Layout, StatusBadge, ProfileLinks, …
│     ├─ pages/                  Login, Dashboard, Jobs, JobDashboard, CandidateIntake,
│     │                          ScreeningList, ScreeningDetail, Compliance, Admin,
│     │                          HowItWorks, AuditLogs
│     └─ utils/                  access roles, safe keyword highlighting
├─ docs/                         traceability, RAG, decisions, diagrams, evaluation JSON,
│                                Postman collection, this guide
├─ sample_data/resumes/          8 synthetic PDF resumes
├─ scripts/                      sample generation, retrieval/fairness evaluation, live smoke test
├─ run.ps1                       starts backend + frontend (user starts servers)
├─ .env.example                  template; real `.env` stays local
└─ README.md
```

`data/` (database, uploads, Chroma, checkpoints), `.env`, `.venv`, `node_modules/` and `frontend/dist/`
are intentionally untracked.

---

## 5. End-to-end functional flow

```
Recruiter creates job + criteria
        │
Hiring manager approves criteria  ── screening blocked until approved
        │
Recruiter uploads PDF
        │
PyMuPDF → pages + sections
        │
PII masking + protected-attribute removal + prompt-injection scan
        │
Section-aware chunking → BGE embeddings → Chroma (collection per resume)
        │
Recruiter starts a screening run
        │
LangGraph: resume_processing → retrieval → assessment → responsible_ai_validation
        │
human_review  ← REAL interrupt(); state saved in SQLite checkpoint
        │
Recruiter inspects sources, overrides if needed, writes rationale
        │
reporting  (HTTP 409 if no decision/rationale)
        │
Optional email draft → explicit confirm → mail client opens
        │
Admin-only audit history (all other roles can export their own activity)
```

### Why criteria approval comes first

Criteria are the measuring stick. If a recruiter could change them after seeing results, the
assessment would no longer be comparable or auditable. Criteria changes create a new version and clear
the old approval. Editing only descriptive job details (title, description) keeps the approval.

### Why a full report requires a human decision

The report is the permanent record. Letting the AI generate it before a decision would blur
accountability and allow an automated “outcome” to exist. `reporting_node` returns an error and the API
returns HTTP 409 when `final_decision` or `rationale` is missing.

---

## 6. Data model

| Entity          | Purpose                      | Important fields                                                                                                        |
| --------------- | ---------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| `User`          | Demo identities and roles    | email, name, role, is_active                                                                                            |
| `Job`           | A role being hired for       | title, description, skills, version, approval state                                                                     |
| `Criterion`     | Measurable requirement       | name, type (mandatory/preferred), weight, description                                                                   |
| `Candidate`     | A person/application         | name, job link                                                                                                          |
| `Resume`        | Uploaded PDF                 | stored path, extracted text, parsed pages/sections, links, privacy metadata                                             |
| `ResumeChunk`   | Section-aware evidence unit  | chunk uid, section, page(s), text                                                                                       |
| `ScreeningRun`  | One resume × one job version | status, criteria snapshot, LLM metadata, retrieved evidence, assessments, validation, coverage, report, timings, errors |
| `Assessment`    | Per-criterion LLM result     | status, support quote, evidence ids, confidence, model                                                                  |
| `HumanDecision` | Final human outcome          | decision, rationale, reviewer, original AI recommendation, timestamp                                                    |
| `AuditEvent`    | Append-only activity record  | actor, role, action, entity, outcome, timestamp                                                                         |

### Snapshots matter

`screening_runs.criteria_snapshot` and `screening_runs.llm_metadata` freeze exactly what the run used:
criterion text/weights, provider, model, attempted models, fallback reason and whether the fallback
succeeded. If a job is edited later, historical candidate pages and final reports do **not** change.
The API falls back to current criteria only when the run’s stored version still equals the job version.

---

## 7. RAG pipeline in detail

### 7.1 Extraction

PyMuPDF extracts text per page. The parser tracks headings (Summary, Skills, Experience, Projects,
Education, Certifications, Achievements, etc.) to assign sections. Page numbers are preserved because
every assessment must cite one.

### 7.2 Privacy transformation (before indexing)

1. Detect PII with Presidio (or regex fallback) and mask it. Only category and count are stored.
2. Remove lines containing protected/proxy attributes (gender, age, religion/caste, marital/family
   status, nationality, disability, photo). Only removed categories are recorded, never the values.
3. Scan for prompt-injection phrases. Offending chunks are excluded from the model’s evidence.
4. The identity/header block is not indexed when real sections exist, so contact details cannot match
   criteria.

### 7.3 Chunking

- Walk the resume line by line while tracking the current section.
- Never mix two sections in one chunk.
- Pack consecutive lines up to 450 characters.
- Each chunk stores `chunk_uid = r<resume>_c<n>`, section, start page, all touched pages and text.
- Embedded text is `"<section>: <text>"` so short skill lists still match semantically.

### 7.4 Retrieval

- For each criterion, embed `"<criterion name>. <description>"` with the BGE query prefix.
- Query the resume’s Chroma collection for a wider candidate pool (default 10).
- Deduplicate near-identical chunks.
- Prefer section diversity and select the final **top 3**.
- Keep similarity score, chunk id, section and page for provenance.

### 7.5 Assessment

One model call per resume receives all criteria plus the selected evidence for each criterion. The
model must return structured JSON with a status and a supporting quote per criterion.

### 7.6 Honest statuses

- **Evidenced** — the cited text clearly demonstrates the criterion.
- **Partially Evidenced** — some related evidence exists but is incomplete.
- **Not Evidenced** — no supporting evidence was found. This is a statement about the resume, not a
  judgment that the candidate lacks the skill.

The prompt and validator forbid negative candidate claims (“no experience”, “not suitable”, “poor
fit”, “unqualified”, etc.).

---

## 8. Responsible-AI validation

`responsible_ai/validation.py` is deterministic and runs after the LLM:

| Check                                       | Failure behavior                                                               |
| ------------------------------------------- | ------------------------------------------------------------------------------ |
| Schema/status values                        | repair retry, then manual review                                               |
| Every cited chunk id exists                 | fatal validation flag                                                          |
| Quote is actually present in cited chunk(s) | fatal; punctuation/curly quotes normalised, multi-chunk bullet joins supported |
| Negative/unsupported candidate claim        | fatal                                                                          |
| Unsupported years-of-experience claim       | flagged                                                                        |
| Protected-attribute reference               | flagged                                                                        |
| Low confidence                              | warning                                                                        |
| Duplicate citations                         | fatal                                                                          |
| Contradictory evidence                      | visible warning                                                                |

Validation never “fixes” the model silently. Warnings are shown to the recruiter, and fatal results
route to human review rather than being auto-finalised.

---

## 9. Evidence coverage (not a score)

```
coverage = Σ(criterion weight × status value) / Σ(weights) × 100
status value: Evidenced = 1.0, Partially Evidenced = 0.5, Not Evidenced = 0.0
```

Mandatory and preferred criteria are reported separately, with counts and gap lists. The advisory text
can only be one of:

- `insufficient_mandatory_evidence` — negative signal
- `review_with_caution` — cautious signal
- `supports_progress` — positive signal
- `assessment_incomplete` — cautious AI take when the assessment could not be completed

Every run always returns a substantive positive, negative, or cautious advisory; validation problems
lower confidence but never leave the reviewer with “no recommendation”. It can never be “hire” or
“reject”. The disclaimer states this is not a hiring probability, performance prediction, or measure
of candidate quality. Incomplete runs explicitly state that they provide no reliable positive or
negative signal and require source review before a human decision.

---

## 10. LangGraph workflow

Six mandatory nodes:

1. `resume_processing`
2. `retrieval`
3. `assessment`
4. `responsible_ai_validation`
5. `human_review`
6. `reporting`

### Real interrupt

`human_review_node` calls LangGraph’s `interrupt()`. The graph stops. Its state is persisted by
`SqliteSaver` in `data/checkpoints.db`. When the recruiter submits a decision, the API resumes the same
thread with `Command(resume=...)`. This survives a backend restart — it is not a normal HTTP pause.

### Failure routing

- Retrieval, assessment or validation failure → `manual_review` → still reaches `human_review`.
- Hard resume-processing failure → `failed` → still reaches `human_review`.
- No failure path can reach `reporting` without a human decision.
- The recruiter may request re-analysis; it is capped at 2 attempts.
- If the live model is unavailable, a clearly labelled deterministic fallback may be used. If the
  fallback also fails, the run remains `manual_review` / “Needs attention”.

### Checkpointing vs database

SQLite `app.db` stores business entities. `checkpoints.db` stores graph execution state. They are
separate on purpose: checkpoint internals should not pollute the domain schema.

---

## 11. Model configuration and fallbacks

Settings come from the repository-root `.env`:

```
LLM_PROVIDER=google
LLM_MODEL=gemini-3.5-flash-lite
LLM_FALLBACK_MODELS=gemini-3.1-flash-lite
LLM_FALLBACK_ON_ERROR=true
GEMINI_API_KEY=...
```

`LLM_PROVIDER=fake` runs fully offline with deterministic output for tests and backup demos.

Fallback policy:

- Provider/auth/quota/unavailability failures may use the deterministic evidence fallback.
- Unexpected assessment failures go to manual review instead of pretending to be a model result.
- The run stores provider, model, attempted models, fallback reason and success.
- The UI labels fallback runs; a failed fallback is labelled as manual review, not as fallback used.
- Fake/fallback output is never presented as live Gemini output.

---

## 12. API surface (high level)

| Method   | Path                                     | Purpose                                                     |
| -------- | ---------------------------------------- | ----------------------------------------------------------- |
| GET      | `/auth/demo-users`                       | seeded demo identities                                      |
| POST     | `/auth/login`                            | demo login; returns HMAC bearer token                       |
| GET      | `/auth/me`                               | current user                                                |
| POST/GET | `/jobs`, `/jobs/{id}`                    | create/list/get jobs                                        |
| PUT      | `/jobs/{id}`                             | edit job details (keeps approval)                           |
| PUT      | `/jobs/{id}/criteria`                    | revise criteria (new version, clears approval)              |
| POST     | `/jobs/{id}/approve`                     | hiring-manager approval                                     |
| DELETE   | `/jobs/{id}`                             | cascade delete                                              |
| GET      | `/jobs/{id}/pipeline`                    | visible per-job pipeline                                    |
| POST     | `/resumes/upload`                        | upload one PDF                                              |
| POST     | `/resumes/upload-batch`                  | upload several PDFs with partial-failure reporting          |
| GET      | `/resumes/{id}/file`                     | authenticated PDF streaming                                 |
| PUT      | `/resumes/{id}/links`                    | recruiter-supplied profile links                            |
| POST     | `/rag/index/{resume_id}`                 | build chunks/embeddings                                     |
| GET      | `/rag/chunks/{resume_id}`                | inspect chunks                                              |
| GET      | `/rag/evidence`                          | evidence preview for a resume + job                         |
| POST     | `/screenings`                            | start a run (requires approved criteria)                    |
| GET      | `/screenings`, `/screenings/{id}`        | list/detail with snapshot + metadata                        |
| POST     | `/screenings/{id}/review`                | record human decision or resume after interrupt             |
| GET      | `/screenings/{id}/report`                | final report; 409 before decision                           |
| POST     | `/screenings/{id}/communication/draft`   | draft email text                                            |
| POST     | `/screenings/{id}/communication/send`    | send confirmed candidate email through SMTP                 |
| GET      | `/dashboard`                             | role-scoped summary                                         |
| GET      | `/audit-logs`                            | admin-only filtered audit history                           |
| GET      | `/audit-logs/export`                     | admin export; other roles may export only their own actions |
| DELETE   | `/audit-logs`                            | admin-only clear, itself audited                            |
| GET      | `/compliance/dashboard`                  | HR-only incidents, governance notes and operational summaries |
| GET      | `/compliance/governance`                 | HR governance checklist                                      |
| GET      | `/admin/overview`                        | users, roles, read-only config                              |
| PATCH    | `/admin/users/{id}`                      | per-user resource permissions and account status            |
| GET      | `/evaluation`, `/fairness`               | measured results from `docs/*.json`                         |

Errors are structured: **401** missing/invalid token, **403** insufficient role, **404** not found,
**409** workflow conflict (e.g. report before decision), **422** validation error.

---

## 13. Frontend map

| Page                  | Purpose              | Notable behavior                                                                                                                         |
| --------------------- | -------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `Login.jsx`           | demo sign-in         | no fake password field; scroll-safe; demo identities                                                                                     |
| `Dashboard.jsx`       | overview             | per-job counts, awaiting review, needs attention, decisions                                                                              |
| `Jobs.jsx`            | jobs + criteria      | create/edit, approval state, per-job screening summary                                                                                   |
| `JobDashboard.jsx`    | one job pipeline     | stage cards including manual review and on hold; candidate comparison; inline decision                                                   |
| `CandidateIntake.jsx` | upload               | reacts to `?job=`, drag/drop, batch upload, name guidance                                                                                |
| `ScreeningList.jsx`   | all runs             | job/stage/search filters, profile links, decision access                                                                                 |
| `ScreeningDetail.jsx` | evidence review      | coverage, criteria snapshot, citations, green keyword highlighting, PDF tab, decision form, report, email, admin-only technical metadata |
| `Compliance.jsx`      | HR governance        | governance tasks, operational reviews and runs needing attention                                                                          |
| `Admin.jsx`           | administration       | per-user read/write/delete permissions, account status, key-configured status (never the key)                                            |
| `AuditLogs.jsx`       | audit explorer       | admin-only full history, IST timestamps, useful CSV export and clear                                                                     |
| `HowItWorks.jsx`      | explanation          | large vertically stacked diagrams, sample evidence table                                                                                 |

### Candidate page details

- Criteria always come from the run’s snapshot, so historical runs stay accurate.
- Each evidence quote highlights approved-criterion terms using a state-free matcher
  (`frontend/src/utils/highlight.js`), so repeated terms and regex characters are safe.
- Failed/manual runs still expose the recruiter decision form.
- The report is self-contained: criterion names and page references are frozen at generation time.
- “Deterministic fallback used” and “fallback also failed, manual review required” are distinct.

---

## 14. Security and governance

- Bearer tokens are HMAC-signed and re-validated on every protected request.
- Roles are read from the database, not trusted from the frontend.
- Resource permissions are configured per user and take effect immediately.
- Workflow-specific actions retain server-side role checks (for example, final candidate decisions).
- Screening requires the criteria version to be approved.
- Resume PDFs are streamed through an authenticated endpoint; there is no public file URL.
- Prompt injection is treated as untrusted data and excluded from evidence.
- Audit events record decisions, approvals, uploads, communication preparation, exports and clears.
- Only system administrators can browse the full audit history; other roles can export their own activity.
- Admin clearing of audit logs is itself audited.
- Compliance incidents list material errors/warnings only; routine “missing evidence” notes are not
  incidents.

---

## 15. Recruiter email: confirmed SMTP delivery

The recruiter post-decision email flow is intentionally separate from HR Operations delivery:

1. Recruiter edits a draft.
2. Recruiter explicitly confirms.
3. The backend sends the message through configured Gmail SMTP and records its delivery mode.

Candidate decision messages, interview invitations, document requests, offers, and joining letters
use editable previews and explicit confirmation before Gmail SMTP delivery. When Gmail SMTP is not
configured, messages remain clearly labelled as simulated. Incoming replies are not integrated; check
the Gmail inbox.

---

## 16. Tests and measured results

### Verified on the current tree

```
backend:  pytest -q                 → 174 passed, 1 deselected
frontend: npm test                  → 7 passed (highlight + date utilities)
frontend: npm run build             → clean production build
```

The deselected test is the real-embedding integration test (`pytest -m integration`).

Coverage includes: approval gate, role enforcement, report-before-decision 409, interrupt +
SQLite checkpoint, re-analysis cap, PII/protected attributes, prompt injection, citation validation,
missing-evidence semantics, criteria snapshots, manual-review routing, fallback metadata, job edits,
link extraction, candidate-name inference, email preparation, PDF serving, audit export/delete.

### Retrieval evaluation (`docs/evaluation_results.json`)

8 synthetic resumes × 5 criteria = 40 labelled queries (28 positive, 12 missing-evidence):

- Precision@3: 80/84 (95%)
- Evidence support rate: 28/28
- Citation accuracy: 28/28
- Missing-evidence accuracy: 12/12 (100%)
- Median retrieval latency: ~0.08 s

Assessments in this evaluation use the deterministic fake client and are labelled as such.

### Fairness check (`docs/fairness_results.json`)

One counterfactual pair differing only in identity details: 1/1 invariant, 0 differences, chunks
identical after identity-header removal. This is a limited check, not proof of fairness.

---

## 17. Demo script (15 minutes)

1. **Recruiter**: create a job with 3–5 measurable criteria; show policy warnings.
2. **Hiring manager**: approve criteria; show that screening is now allowed.
3. **Recruiter**: upload 3 sample resumes.
4. Open the job pipeline; start screening.
5. On the candidate page, show:
   - top-3 evidence per criterion with page/section/chunk id,
   - green criterion-term highlighting,
   - Evidenced / Partially / Not Evidenced honesty,
   - validation warnings,
   - model and fallback metadata.
6. Show the run paused at human review (no report yet; try the report endpoint → 409).
7. Record a decision with rationale; show the final report and the preserved AI recommendation.
8. Prepare an email, confirm, and verify the SMTP send appears in the audit timeline and outbox.
9. Open the Resume PDF tab (authenticated streaming).
10. Show a second candidate with gaps: “Not Evidenced”, never a negative claim.
11. Show the injection resume: detected, excluded, human review still required.
12. **HR**: review governance tasks and operational work.
13. **Admin**: edit a user's read/write/delete access and export audit CSV.
14. Explain deterministic fallback and the difference from live Gemini.

---

## 18. Presentation talking points

### Why RAG instead of sending the whole resume?

- Less prompt injection surface.
- Lower token cost and latency.
- Traceable citations: the recruiter can jump to the exact page and section.
- Smaller context means the model is less likely to wander.

### Why top-3?

- BRD requirement.
- Forces the system to select the strongest evidence rather than dumping text.
- A wider candidate pool (10) is searched first, then deduplicated and diversified, so top-3 is not
  simply “the first three”.

### Why validate the LLM?

- LLMs fabricate quotes and make negative claims.
- Deterministic checks are cheap and independently testable.
- Fatal issues route to human review, not silent correction.

### Why snapshots?

- Jobs change. Historical candidate decisions must remain explainable.
- Snapshotting criteria and model metadata makes every run reproducible and auditable.

### Why LangGraph?

- Human review is a real interruption, not a UI modal.
- Checkpointing survives restarts.
- Failure routing is explicit and testable.
- The graph documents the mandatory workflow.

### Why not just let the AI decide?

- Accountability cannot be delegated to a model.
- Legal/ethical requirements demand a named human decision and rationale.
- The system treats the model as an evidence summariser, not an authority.

### What is the evidence coverage number?

- A transparent weighted arithmetic summary of visible statuses.
- Not a probability, ranking, or quality score.
- Mandatory and preferred criteria are shown separately.

---

## 19. Likely judge questions and short answers

**Q: Does the AI make hiring decisions?**
No. It produces evidence-grounded assessments. Only a recruiter can record shortlist/interview/hold/
reject, with a mandatory rationale, and no report can exist before that.

**Q: How do you prevent hallucinated evidence?**
Every cited chunk must exist, and each quoted segment must appear in the cited chunk text (normalised,
~90% token match for joins). Fatal validation routes to manual review.

**Q: How do you handle bias?**
PII is masked and protected attributes are removed before chunking. Criteria are screened for
discriminatory/vague language. A counterfactual fairness check is included, with explicit limitations.

**Q: What happens if Gemini is down?**
The run can use a clearly labelled deterministic evidence fallback; otherwise it stays in “Needs
attention” for manual review. It never silently auto-finalises.

**Q: How is the human review technically enforced?**
LangGraph `interrupt()` persists state in SQLite. The API resumes the same thread only after an
authorised decision. `reporting_node` refuses without a decision and rationale, returning HTTP 409.

**Q: Can a recruiter approve their own criteria?**
No. Criteria approval is restricted to the hiring manager, and criteria changes clear approval.

**Q: Can links influence scoring?**
No. GitHub/LinkedIn/LeetCode/portfolio links are for manual verification only.

**Q: What about missing evidence?**
It is reported as “Not Evidenced” with a neutral explanation. Validation rejects negative candidate
claims such as “no experience” or “poor fit”.

**Q: Is the email sent automatically?**
No. The recruiter reviews and explicitly confirms the editable draft; FairHire then sends it through
Gmail SMTP. No mail is sent before confirmation.

**Q: What are the limitations?**
Prototype authentication, deterministic keyword bias checks, limited fairness dataset, no OCR/DOCX,
no cloud deployment, and bulk upload still requires individual decisions.

---

## 20. How to run (the user starts servers)

From the repository root:

```powershell
# Backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend

# Frontend (separate terminal)
Set-Location frontend
npm run dev
```

Or `.\run.ps1` to open both. Tests:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m pytest -q
Set-Location ..\frontend
npm test
npm run build
```

Do not commit `.env`, `data/`, `.venv`, `node_modules/` or uploaded resumes.

---

## 21. File-by-file study checklist

Minimum set to understand before presenting:

- `backend/app/api/screenings.py` — run lifecycle, decision gate, report, email, pipeline.
- `backend/app/api/jobs.py` — versioning and approval gate.
- `backend/app/graph/nodes.py` — what each node does and what it writes.
- `backend/app/graph/workflow.py` + `routing.py` — graph wiring and failure policy.
- `backend/app/services/retrieval.py` — pool → dedupe → diverse top-3.
- `backend/app/services/assessment.py` — Gemini client, fallbacks, fake client.
- `backend/app/responsible_ai/validation.py` — citation and phrasing checks.
- `backend/app/services/scoring.py` — coverage formula and advisory text.
- `frontend/src/pages/ScreeningDetail.jsx` — the reviewer experience.
- `frontend/src/pages/JobDashboard.jsx` — pipeline stages.
- `docs/DECISION_AND_SCORING_LOGIC.md` — concise logic reference.
- `docs/02_Requirements_Traceability.md` — BRD mapping.

---

## 22. Current known limitations (say these honestly)

- Demo authentication is not production-grade.
- Criteria policy checks are keyword screens; subtle bias needs human review.
- The fairness result is one counterfactual pair, not a statistical benchmark.
- Presidio falls back to reduced-coverage regex if the spaCy model is unavailable.
- No OCR/DOCX, no cloud deployment.
- Deterministic fallback is clearly labelled and is not a substitute for live-model quality.
- External profile links are manually verified and never scored.

---

_This guide describes the implemented system. Where a number is quoted (tests, metrics), it comes from
the verified local run or the committed `docs/_.json` results.\*
