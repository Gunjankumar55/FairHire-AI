# RecruitLens — Responsible Recruitment Screening Assistant

Evidence-grounded, bias-aware, human-in-the-loop resume screening support (RAG + LangGraph).
**The AI assists the recruiter; a human makes every shortlist/reject/interview decision.**

TCS Xplore League semifinals · deadline 1 December 2026

> Status: **complete mandatory workflow** — job creation, hiring-manager criteria approval, PDF upload, PyMuPDF
> parsing, chunking, Sentence-Transformer embeddings, ChromaDB top-3 retrieval, Gemini structured assessment,
> Responsible-AI validation, Presidio PII masking, protected-attribute exclusion, prompt-injection handling,
> all six LangGraph nodes with a real `interrupt()` and SQLite checkpointing, reviewer-only human decision,
> final report, React frontend, pytest suite, Postman collection.

---

## Evaluation weights (official)

| Area | Weight | Status |
|---|---:|---|
| RAG pipeline and evidence retrieval | 25% | Implemented + measured |
| LangGraph workflow | 20% | Implemented + tested |
| Core functional workflow | 15% | Implemented + tested |
| Evidence-grounded assessment | 15% | Implemented + validated |
| Responsible AI and human control | 10% | Implemented + tested |
| Testing and error handling | 10% | 60 tests pass |
| Documentation and demonstration | 5% | This README + diagrams |

---

## Technology stack (locked)

Frontend: React + JavaScript + Vite (plain CSS) · Backend: Python 3.12 + FastAPI
Database: SQLite + SQLAlchemy (`create_all`) · PDF: PyMuPDF · Embeddings: `BAAI/bge-small-en-v1.5`
Vector store: ChromaDB (one collection per resume) · Workflow: LangGraph
LLM: Google Gemini (configurable via `LLM_MODEL`, `LLM_PROVIDER`) · PII: Microsoft Presidio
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
# (default LLM_PROVIDER=fake runs fully offline with deterministic output)

# 3) Run tests
Set-Location backend
..\.venv\Scripts\python.exe -m pytest -v              # 60 passed, 1 deselected
..\.venv\Scripts\python.exe -m pytest -m integration  # real-embedding test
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
| recruiter@recruitlens.demo | recruiter | create jobs, upload resumes, start screening |
| manager@recruitlens.demo | hiring_manager | approve criteria |
| reviewer@recruitlens.demo | reviewer | accept/override/reanalyse, record decision + rationale |

Backend-issued HMAC bearer tokens; every protected endpoint re-validates the token and the role from
the database. HTTP 401 = invalid/missing token, HTTP 403 = insufficient role. A frontend role change
cannot escalate permissions.

Synthetic resumes only: `sample_data/resumes/candidate_{a,b,c}.pdf`. Never commit `.env`, `.venv`,
`data/`, `node_modules/` or uploaded resumes.

---

## Mandatory workflow (BRD)

Resume upload → PDF processing → chunking → embeddings → ChromaDB → top-3 retrieval per criterion →
Gemini assessment → Responsible-AI validation → LangGraph human-review `interrupt()` → authorized human
decision → final report → audit timeline.

No path bypasses human review. A final report cannot exist before a recorded human decision and rationale
(HTTP 409 otherwise). The AI never shortlists, rejects, interviews or hires.

---

## Key files

```
backend/app/main.py              FastAPI app + routers
backend/app/core/config.py       settings (LLM, RAG, PII, checkpoint DB)
backend/app/core/security.py     demo login tokens + role enforcement
backend/app/database/models.py   User, Job, Criterion, Candidate, Resume, ResumeChunk,
                                 ScreeningRun, Assessment, HumanDecision, AuditEvent
backend/app/database/connection.py  SQLAlchemy engine + demo-user seeding
backend/app/api/auth.py          POST /auth/login, GET /auth/me, /users
backend/app/api/jobs.py          POST/GET jobs, POST /jobs/{id}/approve (hiring_manager only)
backend/app/api/resumes.py       POST /resumes/upload, GET /resumes/{id}
backend/app/api/rag.py           POST /rag/index/{id}, GET /rag/chunks/{id}, GET /rag/evidence
backend/app/api/screenings.py    POST /screenings, GET /screenings/{id},
                                 POST /screenings/{id}/review (reviewer only), GET /screenings/{id}/report,
                                 /audit-logs, /dashboard
backend/app/api/labs.py          GET /evaluation, GET /fairness (read docs/*.json)
backend/app/services/pdf_parser.py   PyMuPDF extraction, pages + sections
backend/app/services/chunking.py     section-aware chunking with page metadata
backend/app/services/embeddings.py   BAAI/bge-small-en-v1.5 wrapper
backend/app/services/vector_store.py ChromaDB, one collection per resume
backend/app/services/retrieval.py    top-3 chunks per criterion + provenance
backend/app/services/rag_pipeline.py chunk -> embed -> index (SQL + Chroma)
backend/app/services/assessment.py   GeminiLLMClient + FakeLLMClient, one call/resume
backend/app/services/scoring.py      evidence coverage + deterministic recommendation
backend/app/responsible_ai/pii.py    Presidio masking (category + count metadata only)
backend/app/responsible_ai/protected.py  protected/proxy-attribute exclusion
backend/app/responsible_ai/validation.py deterministic evidence/schema validation
backend/app/services/audit.py        append-only audit trail
backend/app/graph/state.py           shared ScreeningState
backend/app/graph/nodes.py           six mandatory nodes
backend/app/graph/routing.py         conditional routing
backend/app/graph/workflow.py        graph + SQLite checkpointer
frontend/src/**                      React + Vite UI
scripts/make_sample_resumes.py       synthetic resumes
scripts/evaluate_retrieval.py        real RAG evaluation -> docs/evaluation_results.json
docs/testing/postman_collection.json API verification
```

---

## Test results (verified)

```
pytest -v  ->  60 passed, 1 deselected (integration marker)
pytest -m integration  ->  real embedding model test
```

Test files: `test_api.py`, `test_chunking.py`, `test_parser.py`, `test_policy.py`,
`test_rag_api.py`, `test_auth.py`, `test_responsible_ai.py`, `test_screening_workflow.py`,
`test_langgraph.py`. Fake embeddings + fake LLM for fast deterministic tests; real model behind
`-m integration`.

---

## Measured results (actual, not invented)

`docs/evaluation_results.json` — real retrieval evaluation on the three synthetic resumes
(15 labelled queries, `BAAI/bge-small-en-v1.5`, top-3):

- Recall@3: 8/8 (100%)
- Evidence support rate: 10/10
- Citation accuracy: 10/10
- Missing-evidence accuracy: 7/7 (100%)
- Median latency: ~0.01 s retrieval + assessment; full run ~20 s (BRD target: 30 s)

Live Gemini smoke test (valid key): all 5 criteria Evidenced with citations, Presidio masked 9 PII
entities, validation clean, coverage 100%, human-review interrupt paused correctly, report generated
after reviewer decision.

---

## Diagrams (Mermaid)

- `docs/architecture.mmd` — system architecture
- `docs/rag_pipeline.mmd` — RAG data flow
- `docs/langgraph_workflow.mmd` — six-node workflow + interrupt
- `docs/database_er.mmd` — entity relationship
- `docs/screening_sequence.mmd` — end-to-end sequence
- `docs/role_permissions.mmd` — role-permission matrix

Render with the Mermaid Live Editor (mermaid.live) or any Markdown viewer with Mermaid support.

---

## Demonstration (15 minutes)

1. Log in as recruiter → create a job with 3–5 criteria (policy warnings shown).
2. Log in as hiring manager → approve criteria.
3. Log in as recruiter → upload `candidate_a_strong.pdf` → start screening.
4. Watch RAG: top-3 chunks per criterion in the Evidence Explorer (chunk id, similarity, page).
5. Gemini assessment → Responsible-AI validation → LangGraph pauses at `human_review`.
6. Log in as reviewer → accept/override with mandatory rationale → final report + audit timeline.
7. Candidate B (gaps): `Not Evidenced` shown honestly, never a negative claim.
8. Candidate C (injection): prompt-injection detected, resume treated as untrusted, human review not bypassed.
9. Offline fallback: `LLM_PROVIDER=fake` + saved reports/screenshots.

Fake LLM output is never represented as live Gemini output.

---

## Responsible AI

- PII masked (Presidio) before Gemini/logs; only entity category + count stored.
- Protected attributes excluded before chunking/embedding — never in prompts, retrieval, scoring,
  explanations or logs; only the removed category is recorded.
- Unsupported claims, negative claims, protected references and low confidence are flagged and route
  to human review.
- Prompt injection: resume text stays in a delimited `<EVIDENCE>` block, never overrides system
  instructions; flagged resumes still flow to human review.

---

## Known limitations

- Demo authentication is not production-grade (no password, HMAC bearer token).
- Criteria policy checks are deterministic keyword screens; subtle bias needs human review.
- Presidio fallback to reduced-coverage regex if the spaCy model is unavailable (documented).
- Fairness lab is optional counterfactual testing; passing it does not prove absence of bias.
- No OCR/DOCX, no multi-resume batch, no cloud deployment (all out of MVP scope).
