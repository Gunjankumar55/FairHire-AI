"""Transparent evidence coverage and deterministic advisory recommendation.

This is arithmetic over the reviewer-visible statuses, not a probability or a hiring score.
"""
from app.responsible_ai.validation import STATUSES

STATUS_VALUE = {"Evidenced": 1.0, "Partially Evidenced": 0.5, "Not Evidenced": 0.0}


def has_substantive_recommendation(recommendation: dict | None) -> bool:
    if not recommendation:
        return False
    code = str(recommendation.get("code") or "").casefold()
    text = str(recommendation.get("text") or "").casefold()
    return (
        code not in {"manual_review_required", "no_recommendation"}
        and bool(recommendation.get("label") and text)
        and "no recommendation" not in text
    )


def evidence_coverage(assessments: list[dict], criteria: list[dict]) -> dict:
    by_id = {a["criterion_id"]: a for a in assessments}
    weights = {c["id"]: float(c.get("weight", 1.0)) for c in criteria}
    total_weight = sum(weights.values())
    contributions, weighted = [], 0.0
    for c in criteria:
        a = by_id.get(c["id"], {"status": "Not Evidenced"})
        status = a.get("status", "Not Evidenced")
        value = STATUS_VALUE.get(status, 0.0)
        contribution = weights.get(c["id"], 1.0) * value
        weighted += contribution
        contributions.append({
            "criterion_id": c["id"],
            "criterion": c["name"],
            "type": c["type"],
            "weight": weights.get(c["id"], 1.0),
            "status": status,
            "value": value,
            "weighted_contribution": round(contribution, 4),
        })
    coverage = round(weighted / total_weight * 100, 1) if total_weight else 0.0

    def type_summary(kind: str) -> dict:
        rows = [c for c in contributions if c["type"] == kind]
        weight = sum(row["weight"] for row in rows)
        numerator = sum(row["weight"] * row["value"] for row in rows)
        counts = {status: sum(row["status"] == status for row in rows) for status in STATUS_VALUE}
        return {
            "percentage": round(numerator / weight * 100, 1) if weight else None,
            "criteria_count": len(rows),
            "status_counts": counts,
            "not_evidenced": [row["criterion"] for row in rows
                              if row["status"] == "Not Evidenced"],
            "partial": [row["criterion"] for row in rows
                        if row["status"] == "Partially Evidenced"],
        }

    mandatory = type_summary("mandatory")
    preferred = type_summary("preferred")
    return {
        "label": "Evidence Coverage",
        "percentage": coverage,
        "mandatory": mandatory,
        "preferred": preferred,
        "formula": "sum(criterion weight x evidence value) / sum(weights) x 100",
        "status_values": STATUS_VALUE,
        "total_weight": total_weight,
        "contributions": contributions,
        "mandatory_not_evidenced": mandatory["not_evidenced"],
        "mandatory_partial": mandatory["partial"],
        "disclaimer": ("Evidence coverage describes how much approved-criterion evidence was found in "
                       "this resume. It is not a hiring probability, a prediction of performance, or an "
                       "objective measure of candidate quality."),
    }


def recommend(coverage: dict, validation: dict, model_conclusion: str = "") -> dict:
    """Deterministic advisory text. It can never be 'hire' or 'reject'.

    The advisory is driven by the reviewer-visible criterion statuses. Validation findings are
    stored separately for traceability; they do not turn a strong evidence match into a confusing
    "verify blocking errors" message.
    """
    missing = coverage.get("mandatory_not_evidenced") or []
    partial = coverage.get("mandatory_partial") or []
    mandatory = coverage.get("mandatory") or {}
    preferred = coverage.get("preferred") or {}
    mandatory_count = int(mandatory.get("criteria_count") or 0)
    mandatory_evidenced = int((mandatory.get("status_counts") or {}).get("Evidenced") or 0)
    preferred_partial = preferred.get("partial") or []
    preferred_missing = preferred.get("not_evidenced") or []
    percentage = coverage.get("percentage")
    coverage_note = (
        f" Overall evidence coverage is {percentage}%."
        if isinstance(percentage, (int, float)) else ""
    )

    if missing:
        code = "insufficient_mandatory_evidence"
        stance = "negative"
        label = "Do not advance on current resume evidence"
        text = (
            "Recommendation: do not advance using this resume alone. No supporting evidence was "
            f"found for mandatory criteria: {', '.join(missing)}. This describes the resume record; "
            "it does not prove the candidate lacks these skills. Verify the source resume or request "
            "clarification before making a final decision."
        )
    elif partial:
        code = "review_with_caution"
        stance = "caution"
        label = "Good match — mandatory evidence is mostly complete"
        text = (
            f"The resume fully evidences {mandatory_evidenced} of {mandatory_count} mandatory "
            f"criteria; partially evidenced: {', '.join(partial)}.{coverage_note} "
            "Recommendation: a good evidence-based match with one mandatory area to check. "
            "The recruiter should weigh the partial evidence and record the final decision."
        )
    elif preferred_partial or preferred_missing:
        code = "supports_progress"
        stance = "positive"
        label = "Strong match — all mandatory criteria evidenced"
        gaps = []
        if preferred_partial:
            gaps.append(f"partially evidenced: {', '.join(preferred_partial)}")
        if preferred_missing:
            gaps.append(f"without evidence: {', '.join(preferred_missing)}")
        preferred_note = (
            f" Preferred criteria {('; '.join(gaps))}." if gaps else ""
        )
        text = (
            f"The resume evidences all {mandatory_count} mandatory criteria.{coverage_note}"
            f"{preferred_note} Recommendation: a strong evidence-based match; the recruiter "
            "records the final decision."
        )
    else:
        code = "supports_progress"
        stance = "positive"
        label = "Strong match — all criteria evidenced"
        text = (
            f"The resume evidences all {mandatory_count} mandatory criteria and every preferred "
            f"criterion.{coverage_note} Recommendation: a strong evidence-based match; the recruiter "
            "records the final decision."
        )
    return {
        "code": code,
        "label": label,
        "stance": stance,
        "text": text,
        "model_conclusion": model_conclusion or "",
        "conclusion_is_advisory": True,
        "decision_maker": "authorized_human_reviewer",
        "is_hiring_decision": False,
        "disclaimer": "AI-generated decision support only. A human reviewer must record the final decision.",
    }


def incomplete_assessment_advisory() -> dict:
    """Provide an explicit cautionary take when a run failed before assessment could finish."""
    return {
        "code": "assessment_incomplete",
        "label": "Cautious AI take - assessment incomplete",
        "stance": "caution",
        "text": (
            "This assessment could not be completed, so there is no reliable positive or negative signal. "
            "Review the source resume before deciding."
        ),
        "model_conclusion": "",
        "conclusion_is_advisory": True,
        "decision_maker": "authorized_human_reviewer",
        "is_hiring_decision": False,
        "disclaimer": "AI-generated decision support only. A human reviewer must record the final decision.",
    }
