# Technical Decisions (ADRs)

## ADR-001: SQLite + SQLAlchemy
Status: Accepted. Context: single-machine prototype, BRD names SQLite. Alternative: PostgreSQL.
Consequence: no concurrent-write scaling; SQLAlchemy keeps a later migration possible.

## ADR-002: PyMuPDF for extraction, page-by-page
Status: Accepted. Context: BRD mandates PyMuPDF; page numbers are needed for evidence provenance.
Consequence: text-based PDFs only; scanned PDFs are rejected with a clear error (OCR is optional scope).

## ADR-003: Deterministic criteria policy before any LLM
Status: Accepted. Reason: cheap, explainable, testable, no API quota. Consequence: limited recall; documented
as a limitation, not presented as a guarantee of fairness.

## ADR-004: Resume content treated as untrusted data
Status: Accepted. Step 1 flags injection phrases; later the LLM prompt keeps resume text inside a delimited
evidence block and validates output against a schema.

## ADR-005: ChromaDB, one collection per resume
Status: Accepted. Context: BRD allows ChromaDB or FAISS. Chroma stores text + metadata with the vectors and
persists to disk. One collection per resume keeps candidates isolated (BRD isolation rule).
Alternative: FAISS (faster, but we would store metadata ourselves). Consequence: re-indexing deletes and
recreates the resume's collection.

## ADR-006: Embedding model BAAI/bge-small-en-v1.5 (configurable)
Status: Accepted (provisional). Context: BRD mandates Sentence Transformers; must run locally within the
30-second limit. Small model = fast on a laptop. Model name is an env setting and is stored with every chunk
so older assessments stay traceable. To be compared with bge-base on our own synthetic resumes before the final choice.

## ADR-007: Chunk by section + 450 characters, header not indexed
Status: Accepted. Context: resume sentences are short; a chunk must not mix unrelated sections.
Header (name/contact) is skipped when real sections exist (data minimisation). Consequence: a resume with no
recognisable headings is indexed as one 'header' section (documented limitation).

## ADR-008: Chunks stored in SQL as well as in Chroma
Status: Accepted. Reason: audit and provenance - evidence can be shown from the relational DB even if the vector index is rebuilt.

## ADR-009: Wider retrieval pool, final top three
Status: Accepted. Each approved criterion queries a configurable wider candidate pool (default 10). Exact/near-duplicate passages are removed, then the final set prefers section variety when an alternative is within 0.05 similarity of the best remaining hit. At most three selected passages reach the assessment model. Other deduplicated candidates remain visible to the reviewer only. Similarity is not treated as a probability.

## ADR-010: Multi-role access is composed from server-side role permissions
Status: Accepted. An administrator may assign multiple existing roles. Resource-level read/write/delete access is the union of those roles' fixed server-side permissions; the UI only displays this access. Business-specific authorization still applies, including recruiter-only final decisions. Tokens become stale after a role change and require a new sign-in.

## ADR-011: The assessment pipeline stage records an external step
Status: Accepted. "Assessment given" stores recruiter-entered notes and an audit event; FairHire does not send an assessment or candidate message. It is an intermediate stage and does not create or replace a final human hiring decision.

## ADR-012: Audit clearing is an admin-only hard delete
Status: Accepted. A system administrator can delete stored audit rows to manage storage. The clear operation is then recorded as a new audit event, leaving a record that the deletion occurred.
