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
