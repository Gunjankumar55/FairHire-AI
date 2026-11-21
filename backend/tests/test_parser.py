import pytest

from app.services.pdf_parser import ResumeParseError, parse_pdf
from tests.helpers import SAMPLE_RESUME, make_pdf


def test_valid_pdf_extracts_text_pages_and_sections():
    parsed = parse_pdf(make_pdf([SAMPLE_RESUME]))
    assert parsed.page_count == 1
    assert "FastAPI" in parsed.full_text
    names = [s["name"] for s in parsed.sections]
    assert {"header", "skills", "projects", "education"} <= set(names)
    skills = next(s for s in parsed.sections if s["name"] == "skills")
    assert skills["pages"] == [1] and "Python" in skills["text"]


def test_not_a_pdf_rejected():
    with pytest.raises(ResumeParseError) as e:
        parse_pdf(b"this is plain text, not a pdf")
    assert e.value.code == "not_pdf"


def test_corrupt_pdf_is_controlled_error():
    with pytest.raises(ResumeParseError) as e:
        parse_pdf(b"%PDF-1.4 garbage garbage garbage")
    assert e.value.code in {"unreadable", "no_text"}


def test_blank_pdf_rejected_as_no_text():
    with pytest.raises(ResumeParseError) as e:
        parse_pdf(make_pdf([""]))
    assert e.value.code == "no_text"


def test_too_many_pages_rejected():
    with pytest.raises(ResumeParseError) as e:
        parse_pdf(make_pdf([SAMPLE_RESUME] * 6), max_pages=5)
    assert e.value.code == "too_many_pages"


def test_multi_page_numbers_preserved():
    parsed = parse_pdf(make_pdf([SAMPLE_RESUME, "Experience\nIntern at Acme Corp building Python services for six months."]))
    exp = next(s for s in parsed.sections if s["name"] == "experience")
    assert exp["pages"] == [2]
