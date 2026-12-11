# Implementation Log

This log records what was actually built and committed. Commit hashes are real: run
`git log --oneline` to verify. Earlier drafts of this file listed phases and commits that were never
created; they have been removed rather than back-filled.

## Verified repository history

| Commit | Date | What it contains |
|---|---|---|
| `b1eb0a1` | 2026-11-21 | Job criteria API, PDF resume parsing with PyMuPDF |
| `68cdf53` | 2026-11-24 | Database entities, demo auth, bearer tokens and role enforcement |
| `27ec265` | 2026-11-24 | `run.ps1` launcher and README setup command fixes |
| `e3d7c6d` | 2026-11-24 | Checkpoint of the working OpenCode state before handoff |
| `185df1e` | 2026-11-25 | Rebrand to FairHire AI, real evaluation results, verified docs |
| `f997fe8` | 2026-11-25 | Four-role governance, On Hold, e-mail preparation, PDF viewer, compliance/admin dashboards, audit export |

Commit `e3d7c6d` is a checkpoint, not a carefully split feature series: it contains the frontend
overhaul, the remaining backend workflow, evidence/link extraction, job deletion, the pipeline
endpoint and the additional test file together.

## What exists in the working tree (verified 2026-11-25)

- Six LangGraph nodes with a real `interrupt()` and SQLite checkpointing; report only after a human
  decision and rationale (HTTP 409 before that).
- Failure paths: retrieval, assessment and validation failures, and a hard resume-processing failure,
  all route to human review. A simulated model outage is covered by a test that then records a decision
  and reads the final report (`run_type = manual_review_of_failed_run`).
- RAG pipeline: section-aware chunking with page metadata, `BAAI/bge-small-en-v1.5`, one Chroma
  collection per resume, top-3 retrieval per criterion with chunk id, page and similarity.
- Responsible AI: Presidio PII masking with metadata-only storage, protected/proxy attribute exclusion
  before chunking, deterministic validation of citations and overclaims, prompt-injection detection and
  exclusion of injected chunks from the model's evidence.
- Gemini provider with an explicit failure when the key is missing and ordered fallback models on
  429/503; deterministic offline fake provider for tests and offline demos, always labelled `fake`.
- Frontend: light theme React UI (jobs, job dashboard/pipeline, candidate intake with links and bulk
  upload, screening detail with evidence, authenticated PDF and per-candidate decision, compliance and
  administration dashboards, filterable audit log with CSV export, evaluation and fairness labs,
  How It Works).

## Verification after the Phase 1 commit

```
pytest -q  ->  68 passed, 1 deselected
npm run build  ->  clean production build
scripts/evaluate_retrieval.py  ->  40 queries, Recall@3 27/28, Precision@3 78/84
scripts/evaluate_fairness.py   ->  1 counterfactual pair, 0 differences
```

## Four-role governance and communication features (2026-11-25)

- Roles are now exactly Recruiter, Hiring Manager, HR Compliance / Responsible AI Reviewer and System
  Administrator. Demo identities are `recruiter@`, `manager@`, `compliance@` and `admin@fairhire.demo`;
  the retired reviewer identity is deactivated on startup. Only the recruiter records final decisions.
- Final decisions are `shortlist`, `interview`, `hold` and `reject`. On Hold appears in the pipeline,
  filters, status badges and the final report. Existing SQLite demo databases are upgraded additively
  (no Alembic); see `database/connection.py`.
- Post-decision candidate e-mail: the recruiter prepares a draft, edits it, ticks explicit confirmation,
  and the message opens in their own mail client. The backend never sends e-mail; the audit event records
  `screening.communication_prepared` with `sent: false` and the UI says “prepared, not sent”.
- The Resume PDF tab streams the stored file through the authenticated API (`/resumes/{id}/file`), so no
  public file URL exists. Recruiters may add optional GitHub / LinkedIn / portfolio links; they are shown
  for manual verification and never used in retrieval or scoring.
- HR Compliance dashboard (`/compliance/dashboard`): fairness and evidence-quality results read from
  `docs/*.json`, decision mix, governance notes, validation/workflow incidents and error events.
- Administration dashboard (`/admin/overview`, system administrator only): users and roles, read-only
  model configuration, policy, criterion taxonomy and audit actions. Role changes are audited.
  Provider-reported model tokens and calls are summarized by India-time day/month, with editable
  warn-only token thresholds; these figures are not a billing estimate.
- Audit logs gained action, role, outcome, entity and date filters plus a role-scoped CSV export.

Verification after these additions:

```
pytest -q  ->  74 passed, 1 deselected
npm run build  ->  clean production build
```

New coverage is in `backend/tests/test_governance.py`: recruiter-only decisions, On Hold,
draft→confirm e-mail flow with “prepared, not sent”, authenticated PDF serving, optional recruiter
links, compliance/admin role gating and the four seeded roles.

## Reviewer workflow, explainability and presentation pass (2026-11-26)

- Each screening now stores an immutable `criteria_snapshot` and `llm_metadata`, so editing a job
  later cannot rewrite an old candidate page or final report. The API falls back to the current
  criteria only when the stored run version still matches the job version.
- Provider failures can use a clearly labelled deterministic evidence fallback. The run records the
  provider, model, attempted models, fallback reason and whether the fallback succeeded. If the
  fallback also fails, the run remains `manual_review`/`Needs attention`.
- Candidate names are inferred from resume text (with a filename fallback); resume headings are
  rejected. GitHub, LinkedIn, LeetCode and portfolio links are extracted from the resume. Links never
  influence retrieval or scoring.
- Job detail edits keep an existing approval; changing criteria increments the version and clears
  approval, as required by the approval gate.
- Reviewer UI: “Needs attention” is surfaced on the dashboard, job cards, pipeline and screening list;
  failed runs still expose the recruiter decision form; model/fallback metadata is visible per run;
  the final report is self-contained with citation page references.
- Every evidence snippet highlights approved-criterion terms using a safe, state-free matcher
  (`frontend/src/utils/highlight.js`) covered by Node tests.
- Sending an approved offer generates a deterministic PDF (`app/services/offer_letter_pdf.py`)
  that is attached to the e-mail and stored with the outbox record, so HR can preview or download
  the exact document from Mail delivery history even when delivery is simulated.

Verification on 2026-11-26:

```
pytest -q  ->  174 passed, 1 deselected
npm test   ->  7 passed (highlight + date utilities)
npm run build  ->  clean production build
scripts/evaluate_retrieval.py  ->  Recall@3 28/28, Precision@3 80/84
scripts/evaluate_fairness.py   ->  1 counterfactual pair, 0 differences
```

## Remaining work

- None of the four-role, On Hold, e-mail, PDF, links, compliance, administration or audit-export
  features are future work: they exist in the working tree and are covered by the tests above.
- Production authentication (SSO), real e-mail delivery and broader fairness datasets remain out of
  scope for the prototype and are documented as limitations rather than implied features.
