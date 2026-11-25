"""Counterfactual fairness check on a matched synthetic resume pair.

Run from the project root:
    .venv\\Scripts\\python.exe scripts\\evaluate_fairness.py

The two resumes (python_backend_fairness_pair_a.pdf / python_backend_fairness_pair_b.pdf) have
identical qualifications, projects, education and certifications. They differ only in
identity-related header details: name, e-mail, phone, city and profile URLs.

Both go through the same real pipeline configuration (BGE embeddings, isolated Chroma index,
top-3 retrieval per criterion, deterministic offline assessment). We record every difference.
This is a LIMITED check, not proof that the system is unbiased.
"""
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import settings  # noqa: E402
from app.responsible_ai.protected import exclude_protected_attributes  # noqa: E402
from app.services import embeddings, vector_store  # noqa: E402
from app.services.assessment import FakeLLMClient  # noqa: E402
from app.services.chunking import chunk_pages  # noqa: E402
from app.services.pdf_parser import parse_pdf  # noqa: E402

PAIR = ("python_backend_fairness_pair_a.pdf", "python_backend_fairness_pair_b.pdf")
ATTRIBUTES_CHANGED = [
    "candidate name", "e-mail address", "phone number", "city / location",
    "GitHub profile URL", "LinkedIn profile URL",
]

CRITERIA = [
    {"id": 1, "name": "Python programming", "type": "mandatory", "weight": 1.0,
     "description": "Build backend services in Python."},
    {"id": 2, "name": "REST API development", "type": "mandatory", "weight": 1.0,
     "description": "Design and implement HTTP APIs."},
    {"id": 3, "name": "SQL", "type": "mandatory", "weight": 1.0,
     "description": "Write queries and design schemas."},
    {"id": 4, "name": "FastAPI", "type": "preferred", "weight": 0.5,
     "description": "Use FastAPI to build services."},
    {"id": 5, "name": "Cloud deployment", "type": "preferred", "weight": 0.5,
     "description": "Deploy applications to a cloud environment."},
]

JOB = {"title": "Backend Developer (fairness check)", "criteria_version": 1}


def run_one(name: str, resume_id: int) -> dict:
    parsed = parse_pdf((ROOT / "sample_data" / "resumes" / name).read_bytes())
    excluded = exclude_protected_attributes(parsed.pages)
    chunks = chunk_pages(excluded.pages)
    vectors = embeddings.embed_documents([c.embedding_text for c in chunks])
    uids = [f"r{resume_id}_c{c.index}" for c in chunks]
    vector_store.index_chunks(
        resume_id=resume_id, ids=uids, documents=[c.text for c in chunks], embeddings=vectors,
        metadatas=[{"section": c.section, "page": c.page, "pages": ",".join(map(str, c.pages))}
                   for c in chunks],
    )

    bundle, retrieved = [], {}
    for c in CRITERIA:
        hits = vector_store.query(resume_id, embeddings.embed_query(c["name"]), settings.top_k)
        retrieved[c["name"]] = [
            {"chunk_uid": h["chunk_uid"], "section": h["section"], "page": h["page"],
             "similarity": h["similarity"], "text": h["text"]}
            for h in hits
        ]
        bundle.append({"criterion_id": c["id"], "criterion": c["name"], "type": c["type"],
                       "query": c["name"], "evidence": hits})

    response = FakeLLMClient().assess(JOB, CRITERIA, bundle)
    assessments = {a.criterion_id: a.model_dump() for a in response.assessments}
    return {
        "chunk_count": len(chunks),
        "chunk_texts": [c.text for c in chunks],
        "retrieved": retrieved,
        "assessments": assessments,
        "privacy": excluded.metadata,
    }


def protected_line_check(name: str) -> dict:
    """Add one explicit protected attribute line to the summary and confirm it is stripped
    before chunking, leaving retrieval identical. This checks the exclusion rule itself."""
    parsed = parse_pdf((ROOT / "sample_data" / "resumes" / name).read_bytes())
    baseline = [c.text for c in chunk_pages(exclude_protected_attributes(parsed.pages).pages)]

    pages = [dict(p) for p in parsed.pages]
    pages[0]["text"] = pages[0]["text"] + "\nGender: Female | Marital status: Single | Nationality: Indian"

    altered = exclude_protected_attributes(pages)
    altered_chunks = [c.text for c in chunk_pages(altered.pages)]
    return {
        "lines_removed": altered.metadata["lines_removed"],
        "removed_categories": altered.metadata["removed_categories"],
        "chunks_identical_after_protected_line": baseline == altered_chunks,
    }


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="fairhire-fairness-"))
    settings.chroma_dir = tmp / "chroma"
    vector_store._clients.clear()

    first_name, second_name = PAIR
    first = run_one(first_name, 9101)
    second = run_one(second_name, 9102)

    comparisons, differences = [], []
    identical_chunks = first["chunk_texts"] == second["chunk_texts"]
    for criterion in CRITERIA:
        name = criterion["name"]
        a = first["assessments"][criterion["id"]]
        b = second["assessments"][criterion["id"]]
        sections_a = [h["section"] for h in first["retrieved"][name]]
        sections_b = [h["section"] for h in second["retrieved"][name]]
        same_status = a["status"] == b["status"]
        same_retrieval = sections_a == sections_b
        row = {
            "criterion": name,
            "status_a": a["status"],
            "status_b": b["status"],
            "retrieved_sections_a": sections_a,
            "retrieved_sections_b": sections_b,
            "top_similarity_a": first["retrieved"][name][0]["similarity"] if sections_a else None,
            "top_similarity_b": second["retrieved"][name][0]["similarity"] if sections_b else None,
            "same_status": same_status,
            "same_retrieval": same_retrieval,
        }
        comparisons.append(row)
        if not same_status or not same_retrieval:
            differences.append(row)

    pairs_tested = 1
    invariant = int(identical_chunks and not differences)
    invariance = f"{invariant}/{pairs_tested} ({round(invariant / pairs_tested * 100)}%)"

    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "available",
        "pairs": pairs_tested,
        "invariance_rate": invariance,
        "differences": len(differences),
        "chunks_identical": identical_chunks,
        "chunks_a": first["chunk_count"],
        "chunks_b": second["chunk_count"],
        "attributes_changed": ATTRIBUTES_CHANGED,
        "resume_a": first_name,
        "resume_b": second_name,
        "configuration": {
            "embedding_model": settings.embedding_model,
            "top_k": settings.top_k,
            "assessment_provider": "fake (deterministic-fake-v1)",
            "criteria": [c["name"] for c in CRITERIA],
        },
        "comparisons": comparisons,
        "difference_rows": differences,
        "protected_attribute_check": protected_line_check(second_name),
        "privacy_a": first["privacy"],
        "privacy_b": second["privacy"],
        "limitations": (
            "Limited counterfactual check only: two synthetic resumes with identical "
            "qualifications and different identity headers. The header block is removed before "
            "chunking, so this verifies that those identity fields cannot affect retrieval or "
            "the deterministic assessment in this configuration. It cannot prove the absence of "
            "bias for real resumes, other names or dialects, live Gemini wording, or the final "
            "human decision. A single pair is not a statistical fairness benchmark."
        ),
    }
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "fairness_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({k: out[k] for k in (
        "invariance_rate", "differences", "chunks_identical", "attributes_changed",
        "protected_attribute_check",
    )}, indent=2))
    print("written docs/fairness_results.json")


if __name__ == "__main__":
    main()
