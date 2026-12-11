# FairHire AI

[![CI](https://github.com/Gunjankumar55/FairHire-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/Gunjankumar55/FairHire-AI/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg)](https://www.python.org/)
[![React 18](https://img.shields.io/badge/React-18-61DAFB.svg)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg)](https://fastapi.tiangolo.com/)

**Responsible, evidence-grounded resume screening with a human in the loop.**

FairHire AI helps recruiters review resumes faster without handing the decision to a model. It retrieves cited evidence from each resume, assesses candidates against approved job criteria, and pauses for a human recruiter before any shortlist, hold, or rejection is recorded.

## Overview

FairHire AI is an end-to-end recruitment screening assistant for recruiters, hiring managers, HR operations, and administrators. Each candidate is evaluated against the approved criteria for a specific job, and every AI observation is backed by quoted resume evidence and a page reference.

The AI assists the recruiter. A person makes every final decision.

## Screenshots

| Recruiter dashboard | Candidate pipeline |
|---|---|
| ![Recruiter dashboard](docs/screenshots/dashboard.png) | ![Candidate pipeline](docs/screenshots/pipeline.png) |
| **Every open role, candidate and decision at a glance.** | **Per-job pipeline with evidence coverage and human decision controls.** |
| **Evidence review** | **Screening runs** |
| ![Evidence review](docs/screenshots/candidate-evidence.png) | ![Screening runs](docs/screenshots/screening-runs.png) |
| **Quoted, page-referenced evidence with the workflow paused for a human.** | **Searchable run history with stage, coverage and recorded decision.** |

Screenshots use the bundled synthetic sample data.

## Features

- **Job setup with approval flow** — create jobs from role templates, define criteria, and require hiring-manager approval before screening.
- **Evidence-grounded RAG** — parse PDF resumes, create section-aware chunks, retrieve the strongest evidence per criterion, and deduplicate it into a transparent top-3.
- **Bias-aware assessment** — Gemini evaluates the retrieved evidence while protected attributes and PII are excluded or masked.
- **Human-in-the-loop workflow** — a six-node LangGraph workflow with a real `interrupt()` and SQLite checkpointing; no path bypasses human review.
- **Recruiter decision records** — every shortlist, hold, interview, or rejection decision requires a human rationale and is written to the audit trail.
- **Candidate portal** — private, expiring magic links let candidates review requirements, manage consent, correct their resume before screening, and raise review requests.
- **HR coordination** — interview scheduling, document tracking, offer and joining-letter preparation, onboarding, and an outgoing-message outbox.
- **Optional email delivery** — Gmail SMTP can be configured; otherwise messages are clearly labelled as simulated and never presented as sent.
- **Role-based access** — recruiter, hiring manager, HR operations, and system administrator permissions are enforced server-side.

## How it works

```text
Approved job criteria
        ↓
Resume upload → PDF parsing → section-aware chunking
        ↓
Embeddings → vector index → per-criterion retrieval
        ↓
Deduplicated top-3 evidence → Gemini assessment
        ↓
Responsible-AI validation → human review (interrupt)
        ↓
Human decision + rationale → report → audit trail
```

If retrieval, assessment, or validation fails, the run still pauses for human review and is explicitly labelled as a manual review of a failed run.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React, Vite, plain CSS |
| Backend | Python 3.12, FastAPI, SQLAlchemy |
| Database | SQLite |
| PDF processing | PyMuPDF |
| Embeddings | `BAAI/bge-small-en-v1.5` |
| Vector store | ChromaDB |
| Workflow | LangGraph with SQLite checkpoints |
| LLM | Google Gemini (configurable) |
| PII protection | Microsoft Presidio |
| Tests | pytest, Postman |

The frontend never calls Gemini directly and never sees provider secrets. All model requests go through FastAPI.

## Getting started

### Prerequisites

- Python 3.12+
- Node.js 18+
- Git

### 1. Clone and install

```powershell
git clone git@github.com:Gunjankumar55/FairHire-AI.git
cd FairHire-AI

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

### 2. Configure the environment

```powershell
Copy-Item .env.example .env
```

Edit `.env`:

- Set `GEMINI_API_KEY` and `LLM_PROVIDER=google` for live Gemini assessments.
- Or set `LLM_PROVIDER=fake` to run fully offline with deterministic output.
- SMTP settings are optional. Without them, email delivery runs in simulated mode.

### 3. Start the backend

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend
```

API docs: `http://127.0.0.1:8000/docs`

### 4. Start the frontend

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

App: `http://localhost:5173`

You can also start both servers from the repository root:

```powershell
.\run.ps1
```

### 5. Run tests

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\python.exe -m pytest -m integration
```

The standard suite uses fake embeddings and a fake LLM so it is fast and deterministic. It currently has **175 passing tests**; the integration test downloads and runs the real embedding model.

## Deployment

The repository ships a single-container build that serves the FastAPI API (under `/api`) and the
compiled React app from one origin, so no separate frontend host or CORS setup is required.

```powershell
Copy-Item .env.example .env    # set GEMINI_API_KEY, or use LLM_PROVIDER=fake
docker compose up --build      # http://localhost:8000
```

Runtime data (SQLite, uploads, Chroma vectors, LangGraph checkpoints, embedding cache) lives in the
`fairhire-data` volume at `/data`. Set `FRONTEND_BASE_URL` to the public URL so candidate portal and
application links point at the deployed site.

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for Hugging Face Spaces, Render, split frontend + API
deployment, and the production checklist (strong `AUTH_SECRET`, HTTPS, model key, SMTP, CORS).

## Demo accounts

No password is required in this prototype.

| Email | Role |
|---|---|
| `recruiter@fairhire.demo` | Recruiter |
| `manager@fairhire.demo` | Hiring Manager |
| `hr@fairhire.demo` | HR Operations |
| `admin@fairhire.demo` | System Administrator |

## Project structure

```text
backend/
  app/
    api/            FastAPI routers for jobs, resumes, screenings, HR and admin
    graph/          LangGraph state, nodes, routing and workflow
    responsible_ai/ PII masking, protected-attribute exclusion, validation
    services/       parsing, chunking, embeddings, retrieval, assessment, audit
    database/       SQLAlchemy models and connection setup
frontend/           React + Vite application
sample_data/        Synthetic resumes for local demos
docs/               Architecture, workflow and evaluation notes
scripts/            Sample data and evaluation utilities
```

## Responsible AI principles

- PII is masked before content reaches the LLM or logs.
- Protected attributes are removed before chunking, embedding, retrieval, and scoring.
- Assessments must cite supporting resume evidence; missing evidence is shown as `Not Evidenced`, never as a negative claim.
- Prompt-injection instructions in resumes are treated as untrusted and excluded from model evidence.
- Every final decision is made by an authorised human and recorded with a rationale.
- Failed or uncertain runs are routed to human review rather than silently finalised.
- Candidate consent and correction requests are tracked through the candidate portal.

## Known limitations

- Demo authentication is intentionally simple and is not production-grade.
- The system supports PDF resumes only; OCR and DOCX are out of scope.
- Fairness checks are limited counterfactual comparisons, not a statistical benchmark.
- Real email delivery requires Gmail SMTP credentials; otherwise delivery is simulated.
- Sensitive candidate documents such as PAN, Aadhaar, or bank details are not uploaded or stored.

## Security

Please report security issues privately rather than in a public issue. See [SECURITY.md](SECURITY.md)
for the reporting process and deployment hardening notes.

## License

Released under the [MIT License](LICENSE). Third-party dependencies keep their own licenses.

## Contact

**Gunjankumar Choudhari**
- GitHub: [Gunjankumar55](https://github.com/Gunjankumar55)
- LinkedIn: [gunjanch5](https://www.linkedin.com/in/gunjanch5/)
