# Implementation Log

## Phase 1 - Inspection (2026-11-24)
**What:** Read full BRD v1.2; inspected repo; verified baseline `pytest -v` = 33 passed, 1 deselected.
Found existing foundation: Job/Criterion/Candidate/Resume models, jobs API, resume upload + PyMuPDF,
prompt-injection flagging, RAG services (chunking, embeddings, ChromaDB, retrieval), 33 tests.
Missing: User/RBAC, criteria approval, LangGraph, assessment, Responsible-AI validation, screening APIs,
frontend, docs.
**Decision:** Follow BRD as source of truth; implement mandatory phases in order.

## Phase 2 - Database & authentication (2026-11-24)
**What:** Added User, ScreeningRun, Assessment, HumanDecision, AuditEvent entities; demo users seeded;
HMAC bearer token auth in `app/core/security.py`; `/auth/login`, `/auth/me`, `/users`; role enforcement
via `require_roles(...)`; HTTP 401/403. Updated `config.py` with LLM/PII/checkpoint settings.
**Files:** `app/database/models.py`, `app/database/connection.py`, `app/core/config.py`, `app/core/security.py`,
`app/api/auth.py`, `app/main.py` (routers), `tests/conftest.py` (auth fixtures).
**Tests:** `pytest backend -q` -> 33 passed (existing suite still green).
**Commit:** `feat: add demo users, bearer-token auth and role enforcement`

## Phase 3 - Job criteria approval (2026-11-24)
**What:** Expanded jobs API with responsibilities/skills/experience/certifications fields, criteria
weights, `review_criteria()` (prohibited attributes block; vague/job-relevance warnings), approve endpoint
(hiring_manager only), revise endpoint creates new version and clears approval. Screening start requires
approved criteria.
**Files:** `app/api/jobs.py`, `app/responsible_ai/criteria_policy.py`, `app/database/models.py`
(approved_criteria, criteria_warnings), `app/api/resumes.py` / `app/api/rag.py` (auth deps).
**Tests:** `test_auth.py` RBAC + `test_screening_workflow.py` approval gate.
**Commit:** `feat: hiring-manager criteria approval gate and versioning`

## Phase 4 - Gemini assessment engine (2026-11-24)
**What:** `services/assessment.py` with `GeminiLLMClient` (google-genai v1beta JSON mode) and
`FakeLLMClient` (deterministic, offline), one call per resume, `build_prompt()` with `<EVIDENCE>` block,
`services/scoring.py` evidence coverage + deterministic recommendation (never hire/reject).
**Files:** `app/services/assessment.py`, `app/services/scoring.py`.
**Tests:** `test_responsible_ai.py` scoring + validation units.
**Commit:** `feat: Gemini/fake assessment clients and deterministic evidence coverage`

## Phase 5 - Responsible AI (2026-11-24)
**What:** `responsible_ai/pii.py` Presidio masking (regex fallback, category+count metadata only);
`responsible_ai/protected.py` protected/proxy exclusion before embedding;
`responsible_ai/validation.py` deterministic schema/evidence/provenance/negative-claim/protected-reference
checks; PII engine configurable; test mode uses reduced-coverage regex.
**Files:** `app/responsible_ai/pii.py`, `app/responsible_ai/protected.py`, `app/responsible_ai/validation.py`.
**Tests:** `test_responsible_ai.py` (18 assertions).
**Commit:** `feat: Presidio PII masking, protected-attribute exclusion, evidence validation`

## Phase 6 - LangGraph (2026-11-24)
**What:** `graph/state.py` shared ScreeningState; `graph/nodes.py` six mandatory nodes
(resume_processing, retrieval, assessment, responsible_ai_validation, human_review, reporting);
`graph/routing.py` conditional routing; `graph/workflow.py` graph + SqliteSaver SQLite checkpointing.
Real `interrupt()`, pause/resume via `Command(resume=...)`, re-analysis capped at 2, reporting requires
human decision.
**Files:** `app/graph/{__init__,state,nodes,routing,workflow}.py`, `app/database/models.py`
(assessment_history, evidence_coverage_detail).
**Tests:** `test_langgraph.py` (nodes, interrupt persistence, re-analysis cap).
**Commit:** `feat: LangGraph six nodes, real interrupt, SQLite checkpointing`

## Phase 7 - Screening APIs (2026-11-24)
**What:** `app/api/screenings.py` POST /screenings, GET /screenings/{id}, POST /screenings/{id}/review
(reviewer only), GET /screenings/{id}/report (409 before decision), GET /audit-logs, GET /dashboard;
`app/api/labs.py` GET /evaluation, /fairness read docs JSON; state synced from checkpointer after
invoke/resume so data survives restart.
**Files:** `app/api/screenings.py`, `app/api/labs.py`, `app/main.py`.
**Tests:** `test_screening_workflow.py` end-to-end (start -> pause -> reviewer decision -> report -> 409).
**Commit:** `feat: screening API, human review, final report, audit timeline`

## Phase 8 - React frontend (2026-11-24)
**What:** Vite + React + plain CSS, dark navy/purple theme, sidebar nav. Login (demo users, backend token),
Dashboard (live DB values), Jobs (create + criteria warnings + manager approval), Candidate Intake (upload
approved job, PDF, parsing status, injection flags, start screening), Screening List, Screening Detail
(Assessment / Evidence Explorer / Human Review / Final Report tabs), Audit Logs, Evaluation Lab,
Fairness Lab. Builds cleanly (`npm run build`, ~207 kB JS).
**Files:** `frontend/src/**`, `frontend/package.json`, `vite.config.js`, `index.html`, `src/styles.css`.
**Commit:** `feat: React frontend - login, jobs, intake, assessment, evidence, review, report`

## Phase 9 - Verification (2026-11-24)
**What:** Full pytest suite 60 passed, 1 deselected. Live Gemini smoke test: valid key works end-to-end
(interrupt, all 5 criteria Evidenced with citations, Presidio 9 PII entities masked, validation clean,
coverage 100%, ~20s total under 30s BRD target; invalid key gracefully routes to manual_review).
Real retrieval evaluation `docs/evaluation_results.json`: Recall@3 100%, evidence support 10/10,
citation accuracy 10/10, missing-evidence 100%. Postman collection `docs/testing/postman_collection.json`.
README + 6 Mermaid diagrams.
**Next:** final full run + commit.
