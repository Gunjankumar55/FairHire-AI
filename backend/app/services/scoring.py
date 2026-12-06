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

    Every run gets a substantive advisory. Validation problems lower confidence and ask for human
    scrutiny, but they do not erase the evidence-based signal that the reviewer can see.
    """
    missing = coverage.get("mandatory_not_evidenced") or []
    partial = coverage.get("mandatory_partial") or []
    warning_count = validation.get("warning_count", 0)
    fatal = bool(validation.get("fatal"))
    if fatal:
        code = "review_with_caution"
        stance = "caution"
        label = "Assessment incomplete — human review required"
        evidence_note = (
            f" No resume evidence was found for: {', '.join(missing)}."
            if missing else ""
        )
        text = (
            "The assessment did not pass all validation checks, so it cannot give a reliable "
            "fit signal. Review the original resume and resolve the check before deciding."
            f"{evidence_note}"
        )
    elif missing:
        code = "insufficient_mandatory_evidence"
        stance = "negative"
        label = "Do not advance on current resume evidence"
        text = (
            "Recommendation: do not advance using this resume alone. No supporting evidence was "
            f"found for mandatory criteria: {', '.join(missing)}. This describes the resume record; "
            "it does not prove the candidate lacks these skills. Verify the source resume or request "
            "clarification before making a final decision."
        )
    elif partial or coverage.get("preferred", {}).get("not_evidenced") or warning_count > 0:
        code = "review_with_caution"
        stance = "caution"
        label = "Pause for review — evidence is incomplete"
        gaps = []
        if partial:
            gaps.append(f"partially supported mandatory criteria: {', '.join(partial)}")
        preferred_gaps = coverage.get("preferred", {}).get("not_evidenced") or []
        if preferred_gaps:
            gaps.append(f"preferred criteria without evidence: {', '.join(preferred_gaps)}")
        gap_text = f" Review these gaps: {'; '.join(gaps)}." if gaps else ""
        warning_text = (
            f" There {'is' if warning_count == 1 else 'are'} {warning_count} validation "
            f"warning{'s' if warning_count != 1 else ''} to check."
            if warning_count else ""
        )
        text = (
            "Recommendation: pause before deciding. The available resume evidence is incomplete "
            "or needs closer verification."
            f"{gap_text}{warning_text}"
        )
    else:
        code = "supports_progress"
        stance = "positive"
        label = "Progress to the next human review"
        text = (
            "Recommendation: progress to the next human review. The resume contains supporting "
            "evidence for every mandatory criterion. This is an evidence-based advisory, not a "
            "final hiring decision."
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
