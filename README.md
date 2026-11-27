# FairHire AI — Responsible Recruitment Screening Assistant

Evidence-grounded, bias-aware, human-in-the-loop resume screening support built with RAG + LangGraph.

**The AI assists the recruiter. A human makes every shortlist-for-next-round, interview, hold or reject decision.**

TCS Xplore League semifinals · deadline 1 December 2026

> Status: working end-to-end demo. Job creation → hiring-manager criteria approval → PDF upload →
> parsing → chunking → wider evidence retrieval → deduplicated top-3 selection → Gemini assessment →
> Responsible-AI validation → six-node LangGraph workflow with a real `interrupt()` and SQLite
> checkpoint → human review → optional external assessment stage → final human decision → report →
> recruiter-prepared e-mail (never auto-sent) → audit
> timeline → React UI.

---

## Evaluation weights (official)

| Area | Weight | Status |
|---|---:|---|
| RAG pipeline and evidence retrieval | 25% | Implemented + measured (Precision@3 and Recall@3) |
| LangGraph workflow | 20% | Implemented + tested (real interrupt, checkpoint) |
| Core functional workflow | 15% | Implemented + tested |
| Evidence-grounded assessment | 15% | Implemented + validated |
| Responsible AI and human control | 10% | Implemented + tested |
| Testing and error handling | 10% | 90 passed, 1 deselected |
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
..\.venv\Scripts\python.exe -m pytest -q                    # 90 passed, 1 deselected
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
| recruiter@fairhire.demo | recruiter | create jobs, upload resumes, start screening, record assessment steps and final decisions |
| manager@fairhire.demo | hiring_manager | approve criteria and see every job pipeline |
| compliance@fairhire.demo | compliance | review fairness, evidence quality, screenings needing attention and governance notes |
| admin@fairhire.demo | system_admin | assign multiple roles, inspect composed access, view/export/clear the full audit history |

Only the system administrator can browse the full audit history. Other roles can export a CSV of
their own actions from the Dashboard.

Backend-issued HMAC bearer tokens; every protected endpoint re-validates assigned roles and resource
permissions from the database. Multiple roles combine their server-defined read/write/delete access.
HTTP 401 = invalid/missing token, HTTP 403 = insufficient permission. Changing the role in the
frontend cannot escalate access; a role update requires a new sign-in.

Synthetic resumes only: `sample_data/resumes/*.pdf` (8 files). Never commit `.env`,
`.venv`, `data/`, `node_modules/` or uploaded resumes.

---

## Mandatory workflow (BRD)

Resume upload → PDF processing → chunking → embeddings → wider per-criterion retrieval →
deduplication and diverse top-3 selection → Gemini assessment → Responsible-AI validation →
LangGraph human-review `interrupt()` → optional externally-given assessment stage → authorized human
decision → final report → audit timeline.

No path bypasses human review. A final report cannot exist before a recorded human decision and rationale
(HTTP 409 otherwise). The AI never shortlists, rejects, interviews or hires. If retrieval, assessment or
validation fails, the run still pauses for human review and the report is explicitly labelled
`manual_review_of_failed_run`.

The "Assessment given" pipeline stage only records a recruiter-entered note about an assessment
handled outside FairHire. The application does not send a test or message. It does not replace a final
decision or make a report available.

### Candidate profile links

GitHub, LeetCode, LinkedIn, and portfolio URLs are extracted when present in the resume. If a link is
missing, a recruiter can add it from the screening detail page for manual verification. These links
are never used for retrieval, assessment, or scoring.

---

## Key files

```
backend/app/main.py                 FastAPI app + routers
backend/app/core/config.py          settings (LLM, RAG, PII, checkpoint DB)
backend/app/core/security.py        demo tokens + multi-role resource permissions
backend/app/database/models.py      User, Job, Criterion, Candidate, Resume, ResumeChunk,
                                    ScreeningRun, Assessment, HumanDecision, AuditEvent
backend/app/database/connection.py  SQLAlchemy engine + demo-user seeding
backend/app/api/auth.py             POST /auth/login, GET /auth/me, /users
backend/app/api/jobs.py             jobs CRUD, criteria revisions, /jobs/{id}/approve
backend/app/api/resumes.py          /resumes/upload, /resumes/upload-batch,
                                    /resumes/{id}/file (authenticated PDF), /resumes/{id}/links
backend/app/api/rag.py              /rag/index/{id}, /rag/chunks/{id}, /rag/evidence
backend/app/api/screenings.py       /screenings, /screenings/{id}/review, /report,
                                    /communication/draft + /prepare,
                                    /screenings/{id}/assessment, /jobs/{id}/pipeline,
                                    /audit-logs (+ /export + admin-only delete), /dashboard
backend/app/api/compliance.py       /compliance/dashboard, /compliance/governance
backend/app/api/admin.py            /admin/overview, /admin/users/{id}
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
pytest -q               ->  90 passed, 1 deselected (integration marker)
pytest -m integration   ->  real embedding model test
```

Test files: `test_api.py`, `test_chunking.py`, `test_parser.py`, `test_policy.py`,
`test_rag_api.py`, `test_auth.py`, `test_responsible_ai.py`, `test_screening_workflow.py`,
`test_langgraph.py`, `test_job_features.py`, `test_governance.py`, `test_retrieval.py`. Fake embeddings + fake LLM keep tests fast and
deterministic; the real embedding model is behind `-m integration`.

Covered explicitly: unapproved criteria blocked, multi-role permissions (403), report-before-decision (409),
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

- Recall@3: 28/28 (100%)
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
3. Log in as recruiter → upload several synthetic resumes (`sample_data/resumes/*.pdf`).
4. Open the job dashboard → start screening for individual candidates.
5. Watch RAG: top-3 chunks per criterion in the Evidence Explorer (chunk id, similarity, page).
6. Gemini assessment → Responsible-AI validation → LangGraph pauses at `human_review`.
7. Log in as recruiter → accept/override with a mandatory rationale → final report; open the Resume PDF tab.
8. Prepare the post-decision e-mail, confirm it, and show that the audit log records “prepared, not sent”.
9. Candidate B (gaps): `Not Evidenced` shown honestly, never a negative claim.
10. Candidate C (injection): prompt-injection detected, treated as untrusted, human review not bypassed.
11. Optionally record an externally-given assessment; verify it is an intermediate stage, not a decision.
12. Log in as HR compliance → fairness, evidence quality, incidents and governance; log in as administrator
    → assign multiple roles, inspect effective access and view/export or clear audit history. Other roles can export only their own activity from the Dashboard.
13. Offline fallback: `LLM_PROVIDER=fake` + saved reports/screenshots.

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
