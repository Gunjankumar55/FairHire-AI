# FairHire AI — Responsible Recruitment Screening Assistant

Evidence-grounded, bias-aware, human-in-the-loop resume screening support built with RAG + LangGraph.

**The AI assists the recruiter. A human recruiter makes every shortlist, interview, hold, reject, or selection decision.**

TCS Xplore League semifinals · deadline 1 December 2026

> Status: working end-to-end demo. Job creation → hiring-manager criteria approval → PDF upload →
> parsing → chunking → wider evidence retrieval → deduplicated top-3 selection → Gemini assessment →
> Responsible-AI validation → six-node LangGraph workflow with a real `interrupt()` and SQLite
> checkpoint → human review → final human decision → report →
> recruiter-prepared e-mail (never auto-sent) → HR interview coordination → approved offer and
> joining letters → onboarding → audit timeline → React UI.

---

## Evaluation weights (official)

| Area | Weight | Status |
|---|---:|---|
| RAG pipeline and evidence retrieval | 25% | Implemented + measured (evidence and citation checks) |
| LangGraph workflow | 20% | Implemented + tested (real interrupt, checkpoint) |
| Core functional workflow | 15% | Implemented + tested |
| Evidence-grounded assessment | 15% | Implemented + validated |
| Responsible AI and human control | 10% | Implemented + tested |
| Testing and error handling | 10% | 165 passed, 1 deselected |
| Documentation and demonstration | 5% | This README + diagrams + Postman collection |

---

## Technology stack (locked)

Frontend: React + JavaScript + Vite (plain CSS) · Backend: Python 3.12 + FastAPI
Database: SQLite + SQLAlchemy (`create_all`) · PDF: PyMuPDF · Embeddings: `BAAI/bge-small-en-v1.5`
Vector store: ChromaDB (one collection per resume) · Workflow: LangGraph
LLM: Google Gemini (default `gemini-3.5-flash-lite`, configurable via `LLM_MODEL`, `LLM_PROVIDER`) · PII: Microsoft Presidio
Tests: pytest · API verification: Postman

**Backend-only LLM:** React never calls Gemini and never sees secrets. All model requests pass through FastAPI.

---

## Demo features

- **Role-start job templates** — Python Developer, Java Developer, and Junior Data Analyst templates prefill every create-job field, then stay fully editable.
- **Live screening workflow monitor (admin)** — reads the persisted LangGraph checkpoints and shows each of the six nodes, the `human_review` pause, RAG retrieval facts, and database persistence without changing the run.
- **Plain-language progress for recruiters** — the candidate screening page shows friendly step names, live polling, and the exact pause point, without exposing technical internals.
- **Visible delivery receipts** — confirmed candidate e-mails keep their delivery mode and outbox ID on screen instead of disappearing when a modal closes.
- **Per-candidate delivery history** — each screening lists every confirmed message and whether it was simulated or delivered.
- **HR outgoing-message outbox** — interview invitations, document requests, offers, joining letters, and candidate decisions are all recorded and previewable.
- **Editable interview invitations** — the selected interview time appears in the preview; HR can edit the message before confirming delivery. Incoming replies remain in the configured provider’s inbox and are not synced into FairHire.
- **Optional real delivery** — Gmail SMTP is used when configured; otherwise messages are clearly labelled **simulated** and never claimed as sent.
- **Job and candidate cleanup** — recruiters, HR Operations, and admins can close or reopen a job, and remove one candidate application without deleting the source resume.
- **Candidate portal (private magic link)** — recruiters and HR Operations can create an expiring link for one application. The candidate can view the job and approved requirements, grant or withdraw consent, correct the resume before screening starts, and raise a correction or review request. The portal never exposes AI evidence, confidence, reviewer notes or other candidates.

---

## Setup (Windows PowerShell)

All commands below run from the repository root and assume the venv at `.venv`.

```powershell
# 1) Install backend dependencies (once)
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 2) Create config (once) — .env lives at the REPOSITORY ROOT
Copy-Item .env.example .env
# then edit .env: set GEMINI_API_KEY and LLM_PROVIDER=google for live Gemini
# (LLM_PROVIDER=fake runs fully offline with deterministic output)

# 3) Run tests
Set-Location backend
..\.venv\Scripts\python.exe -m pytest -q                    # 165 passed, 1 deselected
..\.venv\Scripts\python.exe -m pytest -m integration        # real embedding model test
Set-Location ..

# 4) Start API (leave this terminal open)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend
# Open http://127.0.0.1:8000/docs

# 5) Frontend (separate terminal, from repo root)
Set-Location frontend
npm install
npm run dev              # http://localhost:5173
```

Or start both servers at once from the repository root: `.\run.ps1`

Demo users (no password — **prototype authentication only**, not production):

| Email | Role | Can |
|---|---|---|
| recruiter@fairhire.demo | recruiter | create jobs, upload resumes, start screening, record final candidate decisions |
| manager@fairhire.demo | hiring_manager | approve criteria and see every job pipeline |
| hr@fairhire.demo | hr_operations | coordinate interviews, verify documents, prepare approved letters, track onboarding, and review screening incidents and governance tasks |
| admin@fairhire.demo | system_admin | manage per-user read/write/delete permissions, view/export/clear the full audit history |

Only the system administrator can browse the full audit history. Other roles can export a CSV of
their own actions from the Dashboard.

The Administration page also summarizes provider-reported model tokens and calls for the current
India-time day and month. System administrators can set daily and monthly token warning thresholds;
zero disables a threshold, and reaching one only displays a warning—it does not block screening.
These figures are token usage, not a billing or currency estimate.

Backend-issued HMAC bearer tokens; every protected endpoint checks resource permissions and
workflow capabilities from the database. Admin-managed read/write/delete permissions are per user.
HTTP 401 = invalid/missing token, HTTP 403 = insufficient permission. Role-specific workflow actions
are enforced server-side; resource permission changes take effect immediately.

### HR Operations

Recruiter uploads associated with an approved job create an `Applied` application immediately. When
screening starts, that same application advances to `Screening`; recruiter decisions synchronize its
status and decision type into the HR dashboard. Interview decisions remain visible in HR coordination
until an invitation is confirmed as sent. Only recruiters can make final candidate decisions. HR
coordinates interviews and post-selection processing, and a hiring manager must approve offer and
joining letters before HR can mark them sent.

HR e-mail actions use Gmail SMTP only; FairHire does not use Brevo's API. Configure
`SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, and `SMTP_STARTTLS=true`, with `SMTP_USERNAME` and
`SMTP_FROM` set to the sending Gmail address. Set `SMTP_PASSWORD` to a Google App Password created
after enabling 2-Step Verification; do not use the normal Gmail password. With SMTP unconfigured,
messages are clearly labelled as **simulated** and are not delivered. Confirmed messages are stored
in the outbox with their delivery mode. Candidate messages and interview invitations can be edited
before delivery. Incoming candidate replies are not connected to FairHire and must be checked in Gmail.
A hiring manager must still approve offer and joining-letter drafts before HR can send them. After the
candidate accepts an offer and HR records a joining date, HR can prepare the joining letter;
background and bank-check status remains visible but does not block this demo flow.
FairHire tracks document types, requests, verification status, and rejection reasons,
but does not upload or store PAN, Aadhaar, bank, or other sensitive document contents; candidates must
use the organization's secure submission channel.

### Candidate portal (private magic link)

The candidate experience is a **public page** at `/portal/<token>`; it does not use a FairHire staff
login. The unguessable token is the credential, so it works in a normal browser (including an
incognito window) and is safe to demonstrate next to the recruiter screen.

1. Recruiter or HR opens **Candidates**, selects an approved job, and clicks **Send candidate link**
   for a parsed application. The link is shown once with **Copy** and **Open portal** actions.
2. The candidate sees the job, the approved requirements in plain language, the resume already on
   file, the consent text, their application status, and their own requests.
3. The candidate may grant/withdraw consent, replace the resume **before screening starts**, and send
   a correction or review request. Each action writes an audit event.
4. The recruiter sees consent status, link status, and open requests on the Candidates page, and can
   resolve a request from `GET /hr/candidate-requests`.

Creating a new link revokes the previous one. Links expire after `CANDIDATE_INVITE_TTL_HOURS`
(default 168 hours). Set `FRONTEND_BASE_URL` so generated links point at the React app
(default `http://localhost:5173`).

### Public job application link

After a job's criteria are approved, a recruiter or HR can open the job and click
**Application link** to open its settings. Set the validity (1–365 days, default 7) before creating
the first `/apply/<token>` link. Reopening the settings returns the same active URL and expiry;
updating validity changes the existing link without changing its URL. **Close link** revokes it,
while the red X only dismisses the settings panel. A new URL is created only after the previous link
expires or is closed. Closing the job also prevents new applications.

The public page lets a candidate read the job details, enter name/email/phone, consent, and upload
a PDF resume. Internal assessment criteria are not shown on this form. Submission creates the same
`Candidate` → `Resume` → `HRCase` records used by recruiter uploads, records consent, and the
application appears in **Candidates → Resumes parsed and ready for screening**.

The same physical resume may be used for multiple jobs. It is stored once and reused, so a
candidate is never blocked from applying to a second role; submitting the same resume twice for
the **same** job is rejected as `duplicate_application`.

Synthetic resumes only: `sample_data/resumes/*.pdf` (8 files). Never commit `.env`,
`.venv`, `data/`, `node_modules/` or uploaded resumes.

---

## Mandatory workflow (BRD)

Approved-job resume upload → HR application status `Applied` → PDF processing → chunking → embeddings → wider per-criterion retrieval →
deduplication and diverse top-3 selection → Gemini assessment → Responsible-AI validation →
LangGraph human-review `interrupt()` → authorized human
decision → synchronized application status (`Interview`, `Selected`, and other recruiter decisions) →
HR coordination and approved post-selection processing → final report → audit timeline.

No path bypasses human review. A final report cannot exist before a recorded human decision and rationale
(HTTP 409 otherwise). The AI never shortlists, rejects, interviews or hires. If retrieval, assessment or
validation fails, the run still pauses for human review and the report is explicitly labelled
`manual_review_of_failed_run`.

### Job versioning

Jobs start at `1.0`. Editing descriptive job details increments the minor version (`1.0` → `1.1`)
without invalidating approved screening criteria. Changing screening criteria increments the major
version (`1.1` → `2.0`) and requires hiring-manager approval again. No-op edits do not increment the
version, and historical screening runs retain the version and criteria snapshot they used.

### Candidate comparison

Recruiters and hiring managers can select exactly two candidates from the same job pipeline. FairHire
shows a concise Gemini summary of their saved evidence and highlights a pairwise evidence-based pick,
then shows parsed resume sections and criterion statuses side by side with exact supporting quotes and
source pages, strengths, projects, and evidence gaps. Candidates must have assessments from the same
approved criteria version. The comparison pick is not a final hiring decision.

### Candidate profile links

GitHub, LeetCode, LinkedIn, and portfolio URLs are extracted when present in the resume. If a link is
missing, a recruiter can add it from the screening detail page for manual verification. These links
are never used for retrieval, assessment, or scoring.

---

## Key files

```
backend/app/main.py                 FastAPI app + routers
backend/app/core/config.py          settings (LLM, RAG, PII, checkpoint DB)
backend/app/core/security.py        demo tokens + resource permission enforcement
backend/app/database/models.py      User, Job, Criterion, Candidate, Resume, ResumeChunk,
                                    ScreeningRun, Assessment, HumanDecision, HRCase,
                                    HRInterview, HRDocument, AuditEvent
backend/app/database/connection.py  SQLAlchemy engine + demo-user seeding
backend/app/api/auth.py             POST /auth/login, GET /auth/me, /users
backend/app/api/jobs.py             jobs CRUD, criteria revisions, /jobs/{id}/approve
backend/app/api/resumes.py          /resumes/upload, /resumes/upload-batch,
                                    /resumes/{id}/file (authenticated PDF), /resumes/{id}/links
backend/app/api/rag.py              /rag/index/{id}, /rag/chunks/{id}, /rag/evidence
backend/app/api/screenings.py       /screenings, /screenings/{id}/review, /report,
                                    /communication/draft + /send,
                                    /jobs/{id}/pipeline,
                                    /audit-logs (+ /export + admin-only delete), /dashboard
backend/app/api/compliance.py       /compliance/dashboard, /compliance/governance (HR governance workspace APIs)
backend/app/api/admin.py            /admin/overview, /admin/users/{id}
backend/app/api/hr.py               HR dashboard, interview/document workflows, letters, onboarding
backend/app/services/mail_delivery.py SMTP-only delivery with a labelled simulated fallback
backend/app/api/labs.py             GET /evaluation, GET /fairness (read docs/*.json)
backend/app/services/pdf_parser.py  PyMuPDF extraction, pages + sections
backend/app/services/chunking.py    section-aware chunking with page metadata
backend/app/services/embeddings.py  BAAI/bge-small-en-v1.5 wrapper
backend/app/services/vector_store.py ChromaDB, one collection per resume
backend/app/services/retrieval.py   candidate pool, deduplication, diverse final top-3 + provenance
backend/app/services/rag_pipeline.py chunk -> embed -> index (SQL + Chroma)
backend/app/services/assessment.py  GeminiLLMClient + FakeLLMClient, one call/resume
backend/app/services/scoring.py     evidence coverage + deterministic recommendation
docs/DECISION_AND_SCORING_LOGIC.md  retrieval, scoring, review, roles and audit logic
backend/app/responsible_ai/pii.py   Presidio masking (category + count metadata only)
backend/app/responsible_ai/protected.py  protected/proxy-attribute exclusion
backend/app/responsible_ai/validation.py deterministic evidence/schema validation
backend/app/services/audit.py       audit trail writer; system admins can clear stored events
backend/app/graph/state.py          shared ScreeningState
backend/app/graph/nodes.py          six mandatory nodes
backend/app/graph/routing.py        conditional routing (failures route to human review)
backend/app/graph/workflow.py       graph + SQLite checkpointer
frontend/src/**                     React + Vite UI
scripts/make_sample_resumes.py      synthetic resumes (8 files)
scripts/evaluate_retrieval.py       real RAG evaluation -> docs/evaluation_results.json
scripts/evaluate_fairness.py        counterfactual pair check -> docs/fairness_results.json
docs/testing/postman_collection.json API verification
```

---

## Test results (verified)

```
pytest -q               ->  165 passed, 1 deselected (integration marker)
pytest -m integration   ->  real embedding model test
```

Test files: `test_api.py`, `test_chunking.py`, `test_parser.py`, `test_policy.py`,
`test_rag_api.py`, `test_auth.py`, `test_responsible_ai.py`, `test_screening_workflow.py`,
`test_langgraph.py`, `test_job_features.py`, `test_governance.py`, `test_retrieval.py`. Fake embeddings + fake LLM keep tests fast and
deterministic; the real embedding model is behind `-m integration`.

Covered explicitly: unapproved criteria blocked, per-user permission enforcement (403), report-before-decision (409),
prompt-injection resume flagged but not rejected, injection never bypasses human review,
protected attributes excluded before embedding, missing evidence never a negative claim,
re-analysis retry cap, job deletion cascade, bulk upload partial failure, four-role permissions, On Hold,
role-scoped audit export, authenticated PDF serving, recruiter-supplied links, the prepared-not-sent
e-mail flow, and a simulated model outage that still reaches human review and produces a decided report.

---

## Measured results (actual, not invented)

### Retrieval and evidence (`docs/evaluation_results.json`)

Dataset: 8 synthetic resumes × 5 criteria = 40 labelled queries (28 positive, 12 missing-evidence),
`BAAI/bge-small-en-v1.5`, top-3. Includes contextually similar but different experience,
alternative phrasing, a prompt-injection resume and a counterfactual pair.

- Precision@3: 80/84 (95%)
- Evidence support rate: 28/28
- Citation accuracy: 28/28
- Missing-evidence accuracy: 12/12 (100%)
- Median retrieval latency: ~0.08 s

Assessments in this evaluation use the deterministic `FakeLLMClient` so the numbers are reproducible;
the provider is recorded in the output. It is not presented as Gemini output.

### Counterfactual fairness (`docs/fairness_results.json`)

Two resumes with identical qualifications that differ only in name, e-mail, phone, city and profile
URLs. Both go through the same real pipeline configuration.

- Invariance: 1/1 pair (100%), 0 differences
- Chunks identical after identity-header removal: true
- Adding an explicit protected line (`Gender: Female | Marital status: Single | Nationality: Indian`)
  before chunking: the line is removed and chunks stay identical

This is a **limited check**, not proof that the system is unbiased. See the limitations field in the JSON.

---

## Diagrams (Mermaid)

- `docs/architecture.mmd` — system architecture
- `docs/rag_pipeline.mmd` — RAG data flow
- `docs/langgraph_workflow.mmd` — six-node workflow + interrupt
- `docs/database_er.mmd` — entity relationship
- `docs/screening_sequence.mmd` — end-to-end sequence
- `docs/role_permissions.mmd` — role-permission matrix

Render with the Mermaid Live Editor (mermaid.live) or any Markdown viewer with Mermaid support.

For a full study and presentation walkthrough (architecture, workflow logic, API map, data model,
RAG, validation, demo script and likely judge questions), see `docs/PROJECT_GUIDE.md`.

---

## Demonstration (15 minutes)

1. Log in as recruiter → create a job with 3–5 criteria (policy warnings shown).
2. Log in as hiring manager → approve criteria.
3. Log in as recruiter → upload several synthetic resumes (`sample_data/resumes/*.pdf`); each approved-job upload appears in HR as `Applied`.
4. Start screening from Candidate Intake or the job dashboard; the same HR application advances to `Screening`.
5. Select two candidates in the job pipeline and compare their saved criteria statuses, exact quotes,
   page references, parsed resume sections, projects, strengths, and evidence gaps.
6. Watch RAG: top-3 chunks per criterion in the Evidence Explorer (chunk id, similarity, page).
7. Gemini assessment → Responsible-AI validation → LangGraph pauses at `human_review`.
8. Log in as recruiter → accept/override with a mandatory rationale → final report; open the Resume PDF tab.
9. Prepare the post-decision e-mail, confirm it, and verify SMTP delivery and its audit/outbox record.
10. Candidate B (gaps): `Not Evidenced` shown honestly, never a negative claim.
11. Candidate C (injection): prompt-injection detected, treated as untrusted, human review not bypassed.
12. Log in as HR Operations → schedule interviews, review selected candidates, track document statuses,
    prepare letters for manager approval, update onboarding, and review governance incidents in the
    same workspace. Log in as administrator
    → edit each user's resource permissions and view/export or clear audit history. Other roles can export only their own activity from the Dashboard.
13. In HR Operations, send or simulate interview invitations, document requests, approved offers, and joining letters. Every confirmed message appears in the outbox with its delivery mode; simulated messages clearly state that no external e-mail was delivered. As administrator, open **Live screening workflow** to see RAG retrieval, database persistence, and each LangGraph node, including the paused `human_review` step.
14. Offline fallback: `LLM_PROVIDER=fake` + saved reports/screenshots.

Fake LLM output is never represented as live Gemini output.

---

## Responsible AI

- PII masked (Presidio) before Gemini/logs; only entity category + count stored.
- Protected attributes excluded before chunking/embedding — never in prompts, retrieval, scoring,
  explanations or logs; only the removed category is recorded.
- Unsupported claims, negative claims, protected references and low confidence are flagged and route
  to human review.
- Prompt injection: resume text stays in a delimited `<EVIDENCE>` block; chunks carrying injection
  instructions are excluded from the model's evidence and the exclusion is recorded for the recruiter.
- Failed runs are never silently auto-finalised: they pause for a human decision and the report states
  that it is a manual review of a failed run.

---

## Known limitations

- Demo authentication is not production-grade (no password, HMAC bearer token).
- Criteria policy checks are deterministic keyword screens; subtle bias needs human review.
- Presidio falls back to reduced-coverage regex if the spaCy model is unavailable (documented).
- Fairness checking is a limited counterfactual pair, not a statistical benchmark.
- No OCR/DOCX, no cloud deployment (out of MVP scope). Bulk upload is supported, but each candidate is
  still screened and decided individually.
- Real e-mail delivery requires a Gmail App Password and SMTP configuration. Without them, delivery
  stays in the clearly labelled simulated mode. Sensitive document contents are deliberately not
  stored in FairHire; only request and verification metadata is tracked.
