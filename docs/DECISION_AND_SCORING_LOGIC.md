# Decision and Scoring Logic

## Purpose and human authority

FairHire is an evidence-review workflow, not an automated hiring decision system. The model describes
how resume text relates to approved job criteria. A recruiter must inspect the sources and record the
final decision with a rationale. Evidence coverage is not a candidate score, ranking, performance
prediction, or probability of being hired.

## Screening workflow

1. **Approve criteria.** A recruiter creates measurable, job-related criteria. A hiring manager
   approves the version before a resume can be screened. Each criterion is mandatory or preferred and
   has a weight.
2. **Parse and protect.** The resume is extracted page by page. Personal information is masked and
   protected attributes are excluded before chunk embeddings are created. Resume text is treated as
   untrusted data; detected prompt-injection passages are not sent to the model.
3. **Retrieve candidates.** For each criterion, FairHire embeds the criterion name and description
   and queries the resume's vector collection. The default candidate pool is 10 (`RETRIEVAL_CANDIDATE_K`).
4. **Deduplicate and select.** Exact normalized duplicates and near-duplicates (text similarity of at
   least 0.94, for passages of at least 40 characters) are removed. Selection prefers a new resume
   section when its similarity is within 0.05 of the best remaining result. At most the configured
   final top 3 (`TOP_K`) are sent to the assessment model. If an unsafe passage is excluded, fewer
   than three may be sent.
5. **Assess by criterion.** The prompt groups the selected passages under each approved criterion.
   The model returns one evidence status, citation IDs, an exact supporting quote, an explanation,
   confidence, uncertainty, and a possible contradiction flag. A keyword in a skills list alone is
   not proof of applied experience.
6. **Validate.** Deterministic checks verify the criterion, status, citation IDs, quote support,
   protected-attribute references, unsupported negative claims, and unsupported experience claims.
   Duplicate citation IDs are errors. A model-reported contradiction is a reviewer warning; the
   system does not independently determine whether two claims conflict.
7. **Human review.** The workflow pauses for a recruiter to review the cited evidence and record the
   final decision. FairHire does not create an external assessment step.
8. **Final decision and report.** Only an authorized recruiter records **Shortlist for next round**,
   **Interview**, **Selected**, **On hold**, or **Reject**, together with a rationale. The report is unavailable
   until that decision exists. The original AI advisory remains separate from the human decision.

## Evidence statuses

| Status | Meaning |
|---|---|
| **Evidenced** | The cited text directly and sufficiently supports the approved criterion. |
| **Partially Evidenced** | The text is related but incomplete, ambiguous, or limited in context. |
| **Not Evidenced** | Sufficient supporting text was not retrieved or found. This is not a claim that the person lacks the skill. |

Similarity is used to retrieve and order passages only. It is not a probability, quality rating, or
substitute for the cited text. Reviewers can inspect the deduplicated candidate pool separately from
the final passages sent to the model.

## Coverage calculation

Each approved criterion has a configured weight and an evidence value:

| Status | Evidence value |
|---|---:|
| Evidenced | 1.0 |
| Partially Evidenced | 0.5 |
| Not Evidenced | 0.0 |

For criterion *i*, its contribution is `weight_i × evidence_value_i`.

**Overall evidence coverage**

```text
sum(weight_i × evidence_value_i) / sum(weight_i) × 100
```

FairHire also calculates mandatory and preferred coverage separately, using the same weighted
formula within each type. It reports each type's criterion count and counts of Evidenced, Partially
Evidenced, and Not Evidenced criteria. If a type has no criteria, its percentage is `null` rather
than a misleading zero. Mandatory missing and partial criteria are listed as reviewer gaps.

### Worked calculation A: mandatory gap

Criteria: Python (mandatory, weight 1), REST API (mandatory, weight 1), SQL (preferred, weight 0.5).

| Criterion | Type | Status | Contribution |
|---|---|---|---:|
| Python | Mandatory | Evidenced | 1 × 1.0 = 1.0 |
| REST API | Mandatory | Not Evidenced | 1 × 0.0 = 0.0 |
| SQL | Preferred | Evidenced | 0.5 × 1.0 = 0.5 |

```text
Overall   = (1.0 + 0.0 + 0.5) / 2.5 × 100 = 60%
Mandatory = (1.0 + 0.0) / 2.0 × 100       = 50%
Preferred = 0.5 / 0.5 × 100               = 100%
```

Reviewer warning: REST API is a mandatory evidence gap. It does not establish that the person cannot
perform REST API work.

### Worked calculation B: mandatory evidence present

| Criterion | Type | Status | Contribution |
|---|---|---|---:|
| Python | Mandatory | Evidenced | 1 × 1.0 = 1.0 |
| REST API | Mandatory | Evidenced | 1 × 1.0 = 1.0 |
| SQL | Preferred | Partially Evidenced | 0.5 × 0.5 = 0.25 |

```text
Overall   = (1.0 + 1.0 + 0.25) / 2.5 × 100 = 90%
Mandatory = (1.0 + 1.0) / 2.0 × 100         = 100%
Preferred = 0.25 / 0.5 × 100                = 50%
```

Reviewer warning: SQL evidence is partial and should be checked. Coverage does not make the decision.

## Advisory and review warnings

The advisory is deterministic text based on coverage and validation, never a hire/reject decision:

| Condition | Advisory |
|---|---|
| Fatal validation error | A cautionary AI take explains that the evidence is unreliable and requires human review. |
| Assessment cannot be completed | A cautionary AI take explains that no reliable positive or negative signal is available; the reviewer inspects the source and records the decision. |
| One or more mandatory criteria Not Evidenced | Additional attention to the named mandatory gaps. |
| Mandatory partial evidence, preferred evidence gaps, or validation warnings | Review with caution. |
| No gaps or warnings | Evidence supports the approved criteria; human review is still required. |

Validation errors and warnings remain visible on the screening record. Low confidence, partial
evidence, prompt-injection exclusion, contradictory claims, and other warnings call for human
inspection. A fatal citation or safety error prevents the assessment from being treated as validated.

## Pipeline stages and final decisions

Pipeline stages describe work in progress: screening, awaiting review, and needs attention.

The separate final decision is one of:

- **Shortlist for next round**
- **Interview**
- **On hold**
- **Reject**

The decision is made by an authorized recruiter and must include a rationale. An override preserves
the original advisory and is visible in the report and audit record.

## Roles and resource permissions

Admins configure read/write/delete resource permissions per user. The table below describes the
default permissions for each workflow role; an explicit user configuration replaces those defaults.
Business-specific route checks still apply (for example, final decisions require the recruiter role).

| Role | Users & settings | Jobs & criteria | Candidates & resumes | Screenings & reports | Audit logs | Governance & review | HR operations |
|---|---|---|---|---|---|---|---|
| Recruiter | — | Read / write / delete | Read / write | Read / write | Read | — | — |
| Hiring manager | — | Read / write | Read | Read | Read | — | — |
| HR Operations | — | Read | Read | Read | Read | Read / write | Read / write |
| System administrator | Read / write / delete | Read / write / delete | Read / write / delete | Read / write / delete | Read / write / delete | Read / write / delete | Read / write / delete |

**HR Operations** coordinates hiring logistics, reviews screening incidents and governance notes, and
can export its own activity. It does not record the recruiter's final candidate decision.
Permission changes take effect immediately. HR has read access to Jobs & criteria for dashboard context
but does not gain criteria approval or final-decision authority.

## Audit retention

Audit rows are visible according to role-scoped rules. A system administrator can permanently delete
all stored audit events from the Audit Logs page after explicit confirmation. The clear operation is
recorded as a new event after the older rows are deleted. This is a hard delete, not an archive, and
cannot be undone.

## Provider failures and reproducibility

Each screening stores the approved criteria snapshot, selected evidence and provenance, validation,
coverage, model/provider metadata, prompt version, and workflow status. If the configured model
provider fails and deterministic fallback is enabled, the fallback is labelled in the run; it does not
bypass evidence validation or human review. Otherwise, the run remains visible for manual review.

## Limitations

- Semantic retrieval may rank an irrelevant passage highly; the similarity score is not calibrated.
- A relevant passage may not appear in the candidate pool, and section diversity can trade a small
  similarity difference for source variety.
- Resume extraction is text-based; scanned or poorly structured resumes can lose information.
- The contradiction field is model-reported and requires human verification.
- Evidence coverage depends on the approved criteria, their weights, retrieved text, and model status
  labels. It does not measure candidate quality or predict job performance.
- This prototype's demo login and local SQLite persistence are not production authentication or
  high-concurrency infrastructure.
