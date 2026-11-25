# Requirements Traceability (BRD v1.2)

Status is updated only when something is implemented AND verified by a test run.

| BRD requirement | Implementation | Verification | Status |
|---|---|---|---|
| Job with 3-5 mandatory/preferred criteria (5.0, 5.1) | `api/jobs.py` | `test_api.py::test_create_and_get_job` | done |
| Criteria validation: protected attributes / duplicates / vague wording (5.1) | `responsible_ai/criteria_policy.py` | `test_policy.py`, `test_discriminatory_criterion_rejected` | done |
| Hiring-manager approval gate; screening blocked until approved (5.1, 7.1) | `api/jobs.py` approve, `api/screenings.py` | `test_hiring_manager_can_approve`, `test_recruiter_cannot_approve_criteria`, `test_screening_requires_approved_criteria` | done |
| Criteria versioning; re-approval on change (5.1) | `api/jobs.py` revise_criteria, `Job.version` | `test_revision_invalidates_approval` | done |
| Upload one text PDF, max 5 pages, 5 MB (5.2) | `api/resumes.py`, `services/pdf_parser.py` | `test_parser.py`, upload tests | done |
| Extract text + sections with page refs (5.2) | `pdf_parser.split_sections` | `test_multi_page_numbers_preserved` | done |
| Detect unreadable/unsupported/malformed/encrypted/empty files (5.2) | `ResumeParseError` codes | blank/fake/corrupt/wrong-extension/too-many-pages tests | done |
| Detect prompt injection, flag not reject (5.2, rule 7) | `responsible_ai/content_safety.py` | `test_upload_injection_resume_is_flagged_not_rejected` | done |
| Chunking with page/section metadata, stable ids (5.0, 5.3) | `services/chunking.py`, `ResumeChunk` | `test_chunking.py` | done |
| Embeddings BAAI/bge-small-en-v1.5, configurable (5.0, 5.3) | `services/embeddings.py` | `test_rag_api.py`, integration test | done |
| ChromaDB, one collection per resume, re-index replaces (5.0, 5.3) | `services/vector_store.py`, `rag_pipeline.py` | `test_reindex_replaces_old_chunks` | done |
| Wide evidence retrieval, deduplication, diverse final top-3 with provenance (5.0, 5.3) | `retrieval.py`, `GET /rag/evidence`, screening evidence view | `test_wide_retrieval_deduplicates_and_selects_diverse_top_three`, top-3 API and assessment-input tests | done |
| Contextual skill matching (synonyms), no keyword-only (7.6) | `assessment.py` FakeLLM synonyms + Gemini | `test_full_screening_workflow`, evaluation | done |
| Assessment statuses Evidenced/Partially/Not Evidenced (5.0, 8.2) | `assessment.py` CriterionAssessment | `test_full_screening_workflow` | done |
| One LLM call per resume; fake + Gemini clients (8.5) | `assessment.py` | `test_screening_workflow`, live smoke test | done |
| Deterministic validation: schema, evidence ids, provenance, confidence (8.4) | `responsible_ai/validation.py` | `test_responsible_ai.py` | done |
| One repair retry then manual review (8.4) | `assessment.py` assess retry | `test_langgraph.py` | done |
| PII masking Presidio; category+count metadata only (5.5, 10.1) | `responsible_ai/pii.py` | `test_pii_masking_*` | done |
| Protected-attribute exclusion before embedding (5.5, 10.2) | `responsible_ai/protected.py` | `test_protected_attributes_removed_without_values` | done |
| Unsupported-claim detection (10.3) | `responsible_ai/validation.py` | `test_unsupported_negative_claim_is_fatal` | done |
| Prompt-injection resistance; untrusted resume data (7.7, 10.4) | `content_safety.py`, `<EVIDENCE>` block | `cybersecurity_analyst_injection_test.pdf`, `test_upload_injection...` | done |
| LangGraph six nodes with exact names (5.0, 12) | `graph/nodes.py` | `test_all_six_mandatory_nodes_exist` | done |
| Real interrupt + SQLite checkpoint + pause/resume (12) | `graph/workflow.py`, `SqliteSaver` | `test_interrupt_is_persisted_in_sqlite_checkpoint` | done |
| No reporting without human decision; HTTP 409 (13.4, 14) | `api/screenings.py` reporting_node | `test_full_screening_workflow` | done |
| Recruiter-only decision endpoint; 403 for others (5.3, 14) | `api/screenings.py` require_roles("recruiter") | `test_auth.py`, `test_governance.py` | done |
| Original AI recommendation preserved; override visible (13.3) | `HumanDecision.original_recommendation` | `test_full_screening_workflow` | done |
| Mandatory rationale (13.2) | `ReviewIn.rationale min_length=1` | `test_review_requires_rationale_and_valid_state` | done |
| Final decisions shortlist/interview/hold/reject (13.2) | `DECISIONS` set | `test_governance.py` | done |
| Re-analysis loop capped at 2 (12) | `routing.py`, `human_review_node` | `test_reanalysis_loop_and_retry_cap` | done |
| Audit timeline in report (5.7, 13.4) | `AuditEvent`, `reporting_node` | `test_full_screening_workflow` | done |
| Evidence coverage formula, not hiring probability (9) | `services/scoring.py` | `test_coverage_formula_and_mandatory_gap` | done |
| Separate mandatory/preferred coverage, counts and gap warnings | `services/scoring.py`, `ScreeningDetail.jsx` | `test_coverage_reports_mandatory_and_preferred_separately` | done |
| Duplicate citations and contradictory evidence validation | `responsible_ai/validation.py`, assessment reviewer view | `test_duplicate_evidence_ids_are_fatal`, `test_contradictory_evidence_is_visible_as_a_warning` | done |
| Multi-role assignments with composed resource permissions | `core/security.py`, `api/admin.py`, Admin page | `test_multiple_roles_combine_permissions`, `test_crud_permissions_are_enforced_by_resource` | done |
| Intermediate assessment stage without replacing final human decision | `/screenings/{id}/assessment`, job pipeline | `test_assessment_is_an_intermediate_pipeline_stage` | done |
| Admin-only permanent audit deletion with retained deletion event | `DELETE /audit-logs`, Audit Logs page | `test_audit_delete_is_admin_only_and_logs_the_clear` | done |
| HTTP 401/403/404/409/422 structured errors (14) | `api/` error helpers | auth + workflow tests | done |
| Postman collection (17) | `docs/testing/postman_collection.json` | manual | done |
| React frontend connects to real APIs (15) | `frontend/src/` | `npm run build` | done |
| Real evaluation metrics (7.8) | `scripts/evaluate_retrieval.py` -> `docs/evaluation_results.json` | run script | done |
