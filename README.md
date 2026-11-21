# Responsible Recruitment Screening Assistant

Evidence-grounded, bias-aware, human-in-the-loop resume screening support (RAG + LangGraph).
The AI assists the recruiter; **a human makes every shortlist/reject/interview decision.**

> Status: **v0.1 - Step 1 (foundation)**. Implemented: job + criteria API, criteria policy check,
> PDF upload + PyMuPDF parsing, prompt-injection flagging. RAG, LangGraph, assessment and UI are in progress.

## Setup (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # if blocked: Set-ExecutionPolicy -Scope Process Bypass
pip install -r backend\requirements.txt
copy .env.example .env
```

## Run tests
```powershell
cd backend
pytest -v
```

## Run the API
```powershell
cd backend
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/docs for interactive API docs.

## Layout
```
backend/app/api/               HTTP endpoints (jobs, resumes)
backend/app/services/          pdf_parser (more RAG services coming)
backend/app/responsible_ai/    criteria_policy, content_safety
backend/app/database/          SQLAlchemy engine + models
backend/tests/                 pytest suite (synthetic PDFs generated in code)
docs/                          implementation log, decisions, traceability
```
Use synthetic resumes only. Uploaded files and the SQLite DB live in `data/` (git-ignored).
