"""Transparent evidence coverage and deterministic advisory recommendation.

This is arithmetic over the reviewer-visible statuses, not a probability or a hiring score.
"""
from app.responsible_ai.validation import STATUSES

STATUS_VALUE = {"Evidenced": 1.0, "Partially Evidenced": 0.5, "Not Evidenced": 0.0}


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
    """Deterministic advisory text. It can never be 'hire' or 'reject'."""
    if validation.get("fatal"):
        code = "manual_review_required"
        text = ("Validation flags require manual review. The automated assessment cannot be relied on "
                "and no recommendation is made.")
    elif coverage["mandatory_not_evidenced"]:
        code = "insufficient_mandatory_evidence"
        missing = ", ".join(coverage["mandatory_not_evidenced"])
        text = (f"Some mandatory criteria have insufficient evidence ({missing}). Additional reviewer "
                "attention is recommended.")
    elif (coverage.get("mandatory_partial") or
          coverage.get("preferred", {}).get("not_evidenced") or
          validation.get("warning_count", 0) > 0):
        code = "review_with_caution"
        text = ("Available evidence partly supports the approved criteria, with some gaps or validation "
                "warnings. Human review with closer evidence inspection is recommended.")
    else:
        code = "supports_progress"
        text = ("The available evidence supports the approved criteria. Human review is recommended "
                "before any decision is recorded.")
    return {
        "code": code,
        "text": text,
        "model_conclusion": model_conclusion or "",
        "conclusion_is_advisory": True,
        "decision_maker": "authorized_human_reviewer",
        "is_hiring_decision": False,
        "disclaimer": "AI-generated decision support only. A human reviewer must record the final decision.",
    }
