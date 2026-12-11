"""Responsible-AI primitives: PII masking, protected exclusion, provenance validation, scoring."""
from app.responsible_ai.pii import mask_pii
from app.responsible_ai.protected import exclude_protected_attributes
from app.responsible_ai.validation import validate_assessment
from app.core.config import settings
from app.services import scoring


def test_pii_masking_replaces_values_and_reports_only_counts():
    result = mask_pii("Contact Aarav at aarav@example.com or 9876543210.")
    assert "aarav@example.com" not in result.text
    assert "9876543210" not in result.text
    assert "<EMAIL_ADDRESS>" in result.text
    assert result.metadata["entities_masked"] >= 2
    # Metadata must never contain the sensitive value.
    assert "aarav@example.com" not in str(result.metadata)


def test_presidio_engine_available():
    """One real Presidio check (not part of the fast API flow)."""
    assert settings.pii_engine in {"presidio", "regex"}
    if settings.pii_engine != "presidio":
        return
    result = mask_pii("John Smith can be reached at john@example.com.")
    assert result.status == "ok"
    assert "<EMAIL_ADDRESS>" in result.text


def test_protected_attributes_removed_without_values():
    pages = [{"page": 1, "text": "Skills\nPython, SQL\nGender: Female\nDate of Birth: 2000-01-01\n"
                                "Marital status: single\nBuilt REST APIs with FastAPI."}]
    result = exclude_protected_attributes(pages)
    text = result.pages[0]["text"]
    assert "Female" not in text and "2000-01-01" not in text and "single" not in text
    assert "Python, SQL" in text and "FastAPI" in text
    assert sum(result.removed.values()) >= 3


EVIDENCE = [
    {"criterion_id": 1, "evidence": [
        {"chunk_uid": "r1_c0", "page": 1, "section": "projects",
         "text": "Built REST APIs using Python and FastAPI with a MySQL database.", "similarity": 0.8},
    ]},
]
CRITERIA = [{"id": 1, "name": "REST API", "type": "mandatory", "weight": 1.0}]


def _assessment(**overrides):
    base = {
        "criterion_id": 1, "status": "Evidenced", "evidence_chunk_ids": ["r1_c0"],
        "supporting_text": "Built REST APIs using Python and FastAPI with a MySQL database.",
        "confidence": 0.8, "explanation": "The project describes REST APIs built with FastAPI.",
        "missing_or_uncertain": False,
    }
    base.update(overrides)
    return base


def test_valid_assessment_passes():
    result = validate_assessment([_assessment()], CRITERIA, EVIDENCE)
    assert result.fatal is False
    assert not any(f["severity"] == "error" for f in result.flags)


def test_invalid_evidence_id_is_fatal():
    result = validate_assessment([_assessment(evidence_chunk_ids=["r9_c9"])], CRITERIA, EVIDENCE)
    assert result.fatal is True
    assert any(f["type"] == "invalid_evidence_id" for f in result.flags)


def test_duplicate_evidence_ids_are_fatal():
    result = validate_assessment(
        [_assessment(evidence_chunk_ids=["r1_c0", "r1_c0"])], CRITERIA, EVIDENCE
    )
    assert result.fatal
    assert any(flag["type"] == "duplicate_evidence_id" for flag in result.flags)


def test_contradictory_evidence_is_visible_as_a_warning():
    result = validate_assessment(
        [_assessment(contradictory_evidence=True)], CRITERIA, EVIDENCE
    )
    assert not result.fatal
    assert any(flag["type"] == "contradictory_evidence"
               and flag["severity"] == "warning" for flag in result.flags)


def test_supporting_text_must_come_from_cited_chunk():
    result = validate_assessment([_assessment(supporting_text="Led a team of ten engineers.")],
                                 CRITERIA, EVIDENCE)
    assert result.fatal is True
    assert any(f["type"] == "supporting_text_mismatch" for f in result.flags)


def test_unsupported_negative_claim_is_fatal():
    result = validate_assessment([_assessment(explanation="The candidate lacks SQL experience.")],
                                 CRITERIA, EVIDENCE)
    assert result.fatal is True
    assert any(f["type"] == "unsupported_negative_claim" for f in result.flags)


def test_protected_attribute_reference_is_fatal():
    result = validate_assessment([_assessment(explanation="The candidate is male and young.")],
                                 CRITERIA, EVIDENCE)
    assert result.fatal is True
    assert any(f["type"] == "protected_attribute_reference" for f in result.flags)


def test_low_confidence_is_a_warning_not_a_pass():
    result = validate_assessment([_assessment(confidence=0.3)], CRITERIA, EVIDENCE)
    assert result.fatal is False
    assert any(f["type"] == "low_confidence" for f in result.flags)


def test_missing_criterion_assessment_is_fatal():
    result = validate_assessment([], CRITERIA, EVIDENCE)
    assert result.fatal is True
    assert any(f["type"] == "missing_assessment" for f in result.flags)


def test_not_evidenced_is_not_a_negative_claim():
    a = _assessment(status="Not Evidenced", evidence_chunk_ids=[], supporting_text="",
                    missing_or_uncertain=True,
                    explanation="No evidence was retrieved; this is not a negative finding.")
    result = validate_assessment([a], CRITERIA, EVIDENCE)
    assert result.fatal is False
    assert any(f["type"] == "missing_evidence" for f in result.flags)


def test_coverage_formula_and_mandatory_gap():
    criteria = [
        {"id": 1, "name": "A", "type": "mandatory", "weight": 2.0},
        {"id": 2, "name": "B", "type": "preferred", "weight": 1.0},
    ]
    assessments = [
        {"criterion_id": 1, "status": "Evidenced"},
        {"criterion_id": 2, "status": "Not Evidenced"},
    ]
    cov = scoring.evidence_coverage(assessments, criteria)
    assert cov["percentage"] == 66.7  # (2*1 + 1*0) / 3 * 100
    assert cov["disclaimer"]
    rec = scoring.recommend(cov, {"fatal": False, "warning_count": 0})
    assert "reject" not in rec["text"].lower() and "hire" not in rec["text"].lower()
    assert rec["is_hiring_decision"] is False


def test_coverage_reports_mandatory_and_preferred_separately():
    criteria = [
        {"id": 1, "name": "Python", "type": "mandatory", "weight": 1.0},
        {"id": 2, "name": "REST API", "type": "mandatory", "weight": 1.0},
        {"id": 3, "name": "SQL", "type": "preferred", "weight": 0.5},
    ]
    assessments = [
        {"criterion_id": 1, "status": "Evidenced"},
        {"criterion_id": 2, "status": "Not Evidenced"},
        {"criterion_id": 3, "status": "Evidenced"},
    ]
    first = scoring.evidence_coverage(assessments, criteria)
    assert first["percentage"] == 60.0
    assert first["mandatory"]["percentage"] == 50.0
    assert first["preferred"]["percentage"] == 100.0
    assert first["mandatory"]["status_counts"]["Not Evidenced"] == 1
    assert first["mandatory"]["not_evidenced"] == ["REST API"]

    assessments[1]["status"] = "Evidenced"
    assessments[2]["status"] = "Partially Evidenced"
    second = scoring.evidence_coverage(assessments, criteria)
    assert second["percentage"] == 90.0
    assert second["mandatory"]["percentage"] == 100.0
    assert second["preferred"]["percentage"] == 50.0


def test_recommendation_is_direct_without_treating_missing_evidence_as_missing_skill():
    criteria = [
        {"id": 1, "name": "Java service development", "type": "mandatory", "weight": 1.0},
    ]
    coverage = scoring.evidence_coverage([], criteria)

    recommendation = scoring.recommend(coverage, {"fatal": False, "warning_count": 0})

    assert recommendation["label"] == "Do not advance on current resume evidence"
    assert "Recommendation: do not advance" in recommendation["text"]
    assert "does not prove the candidate lacks these skills" in recommendation["text"]
    assert recommendation["is_hiring_decision"] is False


def test_fatal_validation_still_returns_an_evidence_based_advisory():
    criteria = [
        {"id": 1, "name": "Java", "type": "mandatory", "weight": 1.0},
        {"id": 2, "name": "SQL", "type": "mandatory", "weight": 1.0},
        *[
            {"id": criterion_id, "name": f"Preferred {criterion_id}", "type": "preferred", "weight": 1.0}
            for criterion_id in range(3, 19)
        ],
    ]
    assessments = [
        {"criterion_id": 1, "status": "Evidenced"},
        {"criterion_id": 2, "status": "Evidenced"},
        *[
            {"criterion_id": criterion_id, "status": "Evidenced"}
            for criterion_id in range(3, 18)
        ],
        {"criterion_id": 18, "status": "Not Evidenced"},
    ]
    cov = scoring.evidence_coverage(assessments, criteria)
    assert cov["percentage"] == 94.4
    assert cov["mandatory"]["percentage"] == 100.0
    rec = scoring.recommend(
        cov,
        {
            "fatal": True,
            "warning_count": 1,
            "error_count": 1,
            "flags": [{
                "severity": "error",
                "type": "supporting_text_mismatch",
                "message": "Supporting text does not appear in the cited chunk(s).",
            }],
        },
    )
    assert rec["code"] == "supports_progress"
    assert rec["stance"] == "positive"
    assert rec["label"] == "Strong match — all mandatory criteria evidenced"
    assert "all 2 mandatory criteria" in rec["text"]
    assert "Preferred criteria without evidence" in rec["text"]
    assert "blocking" not in rec["text"].lower()
    assert "no recommendation is made" not in rec["text"].lower()
    assert rec["is_hiring_decision"] is False


def test_incomplete_assessment_has_cautionary_ai_take():
    rec = scoring.incomplete_assessment_advisory()
    assert rec["stance"] == "caution"
    assert rec["label"] and rec["text"]
    assert "positive or negative signal" in rec["text"]
    assert rec["is_hiring_decision"] is False


def test_legacy_empty_recommendation_is_not_substantive():
    assert not scoring.has_substantive_recommendation({
        "code": "manual_review_required",
        "label": "Needs review",
        "text": "No recommendation is made.",
    })
    assert not scoring.has_substantive_recommendation({
        "code": "no_recommendation",
        "label": "Needs review",
        "text": "Review this candidate.",
    })
