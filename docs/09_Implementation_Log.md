# Implementation Log

## Step 1 - Foundation (2026-11-21)
**What:** FastAPI app, SQLite models (Job, Criterion, Candidate, Resume), job creation with criteria policy
check, PDF upload with PyMuPDF parsing (pages + sections), prompt-injection flagging, pytest suite.

**Why:** Every later stage (chunking, retrieval, LangGraph) needs structured, page-aware resume text and
approved criteria. Controlled errors for bad files are a BRD requirement.

**How:**
- `parse_pdf` validates magic bytes, opens with PyMuPDF, rejects encrypted / >5 pages / (almost) no text, extracts
  text per page, then `split_sections` groups lines under known headings (skills, projects, ...).
- Criteria are checked against prohibited-attribute regex lists before a job is created (HTTP 422 with details).
- Uploaded files are saved under a random UUID name, never the user's filename.
- Resume text is untrusted: injection phrases set `parse_status = flagged` and are listed in `injection_flags`.

**Files:** see `backend/app/` and `backend/tests/`.
**Config:** `MAX_UPLOAD_MB=5`, `MAX_PAGES=5` (`.env`), min 50 extracted characters.

**Test results:** _to be filled in after the first real `pytest -v` run on the dev machine._
**Issues / fixes:** _none recorded yet._
**Git commit:** _add hash after committing._

**Known limits (Step 1):** keyword-based criteria policy misses subtle discrimination and can false-positive
(e.g. the word "age"); injection detection is heuristic; section detection needs standard headings; no OCR;
criteria "approval" is automatic validation only (no hiring-manager approval workflow yet);
job re-versioning endpoint not built (the `version` column is in place).
