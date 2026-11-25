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
  upload, screening detail with evidence and per-candidate decision, audit log, evaluation and fairness
  labs, How It Works).

## Verification at this point

```
pytest -q  ->  68 passed, 1 deselected
npm run build  ->  clean production build
scripts/evaluate_retrieval.py  ->  40 queries, Recall@3 27/28, Precision@3 78/84
scripts/evaluate_fairness.py   ->  1 counterfactual pair, 0 differences
```

## Remaining work

- Four-role model (Recruiter, Hiring Manager, HR Compliance / Responsible AI Reviewer, System
  Administrator) with the recruiter recording final decisions, replacing the current three-role demo.
- Compliance and administration dashboards, expanded audit filters/export, embedded authenticated PDF
  viewer, On Hold decision and post-decision e-mail preparation flow.
- Documentation must be updated alongside each of those changes; no feature is described before it
  exists.
