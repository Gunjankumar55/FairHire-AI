"""HR Compliance / Responsible AI dashboards.

Everything here is computed from stored records or from the real evaluation files in docs/.
Nothing is hard-coded as a result.
"""
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import PROJECT_ROOT, settings
from app.core.security import get_current_user
from app.database.connection import get_db
from app.database.models import Candidate, HumanDecision, Job, Resume, ScreeningRun, User
from app.responsible_ai.criteria_policy import PROHIBITED_PATTERNS

router = APIRouter(tags=["compliance"])

GOVERNANCE = [
    "A person makes every shortlist, interview, hold or reject decision.",
    "A final report is created only after the reviewer records a reason.",
    "Personal traits that are unrelated to the job are excluded from screening.",
    "Personal contact details are hidden before AI review; only summary counts are kept.",
    "Instructions embedded in a resume are treated as untrusted text, not followed.",
    "Assessment statements must be supported by a quote from the resume.",
    "Quality checks use repeatable sample data and are not entered by hand.",
    "This demo uses test sign-in; use synthetic or otherwise approved resume data.",
]

_FLAG_MESSAGES = {
    "contradictory_evidence": "The resume contains conflicting statements. Compare both quoted passages.",
    "unsupported_negative_claim": "An assessment includes a negative statement that is not supported by the resume. Do not rely on it.",
    "protected_attribute_reference": "An assessment may mention personal details unrelated to the role. Review the source and do not use those details.",
    "unsupported_experience_claim": "An experience claim could not be verified in the resume.",
    "missing_citation": "An assessment point is missing a supporting resume quote.",
    "missing_supporting_text": "An assessment point is missing the exact resume wording it relies on.",
    "supporting_text_mismatch": "A quoted statement could not be matched to the resume. Check the original document.",
    "invalid_evidence_id": "A resume-source reference could not be verified. Check the quoted evidence before deciding.",
    "invalid_status": "An assessment result needs manual review.",
    "invalid_confidence": "An assessment result needs manual review.",
    "duplicate_assessment": "A criterion was assessed more than once. Review that result.",
    "missing_assessment": "A criterion has no assessment result. Review it manually.",
    "unknown_criterion": "An assessment does not match the approved job criteria. Review it manually.",
}


def _flag_message(flag: dict) -> str:
    return _FLAG_MESSAGES.get(
        flag.get("type"),
        "A screening check needs human review. Check the resume evidence before deciding.",
    )


def _read_docs(name: str) -> dict | None:
    path: Path = PROJECT_ROOT / "docs" / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@router.get("/compliance/dashboard")
def compliance_dashboard(user: User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    runs = db.query(ScreeningRun).all()
    decisions = db.query(HumanDecision).all()
    fairness = _read_docs("fairness_results.json")
    evaluation = _read_docs("evaluation_results.json")

    decision_mix = Counter(d.final_decision for d in decisions)
    override_count = sum(1 for d in decisions if d.action == "override")
    incidents = []
    # Routine "missing evidence" / "partial evidence" notes are expected review information, not
    # incidents. Only errors and material warnings belong on the compliance attention list.
    routine_flags = {"missing_evidence", "partial_evidence", "low_confidence"}
    for run in runs:
        all_flags = (run.validation or {}).get("flags") or []
        flags = [f for f in all_flags
                 if f.get("severity") in ("warning", "error")
                 and f.get("type") not in routine_flags]
        errors = run.errors or []
        if not errors and not flags:
            continue
        resume = db.get(Resume, run.resume_id)
        candidate = db.get(Candidate, resume.candidate_id) if resume else None
        job = db.get(Job, run.job_id)
        incidents.append({
            "screening_id": run.id,
            "candidate": candidate.display_name if candidate else f"Resume {run.resume_id}",
            "job": job.title if job else None,
            "status": run.status,
            "errors": errors[:5],
            "validation_flags": [
                {"message": _flag_message(f)}
                for f in flags[:8]
            ],
            "flag_count": len(flags),
            "created_at": run.created_at.isoformat() if run.created_at else None,
        })
    incidents.sort(key=lambda x: x["created_at"] or "", reverse=True)

    injection_flagged = db.query(Resume).filter(Resume.parse_status == "flagged").count()
    protected_removed = Counter()
    for run in runs:
        cats = ((run.privacy or {}).get("protected_attributes") or {}).get("removed_categories") or {}
        protected_removed.update(cats)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "counts": {
            "jobs": db.query(Job).count(),
            "approved_jobs": db.query(Job).filter(Job.approval_status == "approved").count(),
            "resumes": db.query(Resume).count(),
            "screenings": len(runs),
            "awaiting_review": sum(1 for r in runs if r.status == "awaiting_review"),
            "decisions": len(decisions),
            "overrides": override_count,
        },
        "decision_mix": {
            "shortlist": decision_mix.get("shortlist", 0),
            "interview": decision_mix.get("interview", 0),
            "hold": decision_mix.get("hold", 0),
            "reject": decision_mix.get("reject", 0),
        },
        "fairness": {
            "status": "available" if fairness else "not_run",
            "invariance_rate": (fairness or {}).get("invariance_rate"),
            "pairs": (fairness or {}).get("pairs"),
            "differences": (fairness or {}).get("differences"),
            "chunks_identical": (fairness or {}).get("chunks_identical"),
            "limitations": (fairness or {}).get("limitations"),
            "generated_at": (fairness or {}).get("generated_at"),
        },
        "evaluation": {
            "status": "available" if evaluation else "not_run",
            "recall_at_3": ((evaluation or {}).get("metrics") or {}).get("recall_at_3"),
            "precision_at_3": ((evaluation or {}).get("metrics") or {}).get("precision_at_3"),
            "citation_accuracy": ((evaluation or {}).get("metrics") or {}).get("citation_accuracy"),
            "missing_evidence_accuracy": ((evaluation or {}).get("metrics") or {}).get(
                "missing_evidence_accuracy"),
            "dataset_size": (evaluation or {}).get("dataset_size"),
            "generated_at": (evaluation or {}).get("generated_at"),
        },
        "privacy": {
            "injection_flagged_resumes": injection_flagged,
            "protected_categories_removed": dict(protected_removed),
            "pii_engine": settings.pii_engine,
        },
        "governance_notes": GOVERNANCE,
        "prohibited_criteria_categories": sorted(PROHIBITED_PATTERNS),
        "incidents": incidents[:20],
        "recent_decisions": [
            {
                "screening_id": d.screening_run_id,
                "final_decision": d.final_decision,
                "action": d.action,
                "rationale": d.rationale,
                "recorded_by": (db.get(User, d.reviewer_id).name
                                if db.get(User, d.reviewer_id) else None),
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in sorted(decisions, key=lambda d: d.created_at.isoformat() if d.created_at else "",
                            reverse=True)[:10]
        ],
    }


@router.get("/compliance/governance")
def governance_notes(user: User = Depends(get_current_user)):
    return {"notes": GOVERNANCE, "policy_version": "responsible-ai-v1"}
