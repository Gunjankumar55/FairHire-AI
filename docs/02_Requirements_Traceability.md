# Requirements Traceability (BRD v1.2)

Status is updated only when something is implemented AND verified by a test run.

| BRD requirement | Implementation | Verification | Status |
|---|---|---|---|
| Job with 3-5 mandatory/preferred criteria (5.0, 5.1) | `api/jobs.py` | `test_api.py::test_create_and_get_job`, `test_fewer_than_3_criteria_rejected` | Step 1 (pending first run) |
| Validate criteria for discriminatory requirements (5.1) | `responsible_ai/criteria_policy.py` | `test_policy.py`, `test_discriminatory_criterion_rejected` | Step 1 |
| Upload one text PDF, max 5 pages (5.2) | `api/resumes.py`, `services/pdf_parser.py` | `test_parser.py`, `test_api.py` upload tests | Step 1 (pending first run) |
| Extract text + sections with page refs (5.2) | `pdf_parser.split_sections` | `test_multi_page_numbers_preserved` | Step 1 |
| Detect unreadable/unsupported/malformed files (5.2) | `ResumeParseError` codes | blank / fake / corrupt / wrong-extension tests | Step 1 |
| Detect prompt injection (5.2, rule 7) | `responsible_ai/content_safety.py` | `test_upload_injection_resume_is_flagged_not_rejected` | Step 1 (detection only) |
| Chunking, embeddings, ChromaDB, top-3 retrieval (5.0) | - | - | Step 2 |
| LangGraph 6 nodes + human interrupt (5.0, 5.6) | - | - | Step 3 |
| Assessment, validation, PII masking | - | - | Steps 4-5 |
