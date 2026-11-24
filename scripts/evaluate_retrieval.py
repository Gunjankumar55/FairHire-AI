"""Actual retrieval + evidence-support evaluation on the three synthetic resumes.

Run from the project root:
    .venv\\Scripts\\python.exe scripts\\evaluate_retrieval.py

Uses the real BAAI/bge-small-en-v1.5 embedding model and an isolated temporary Chroma index.
The assessment/citation checks use the deterministic FakeLLMClient so results are reproducible;
the provider is recorded in the output. No number is invented: every metric is computed below.
"""
import json
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import settings  # noqa: E402
from app.responsible_ai.protected import exclude_protected_attributes  # noqa: E402
from app.responsible_ai.validation import validate_assessment  # noqa: E402
from app.services import embeddings, vector_store  # noqa: E402
from app.services.assessment import FakeLLMClient  # noqa: E402
from app.services.chunking import chunk_pages  # noqa: E402
from app.services.pdf_parser import parse_pdf  # noqa: E402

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

# Manually labelled expected evidence section per resume/criterion. None = no evidence expected.
EXPECTED = {
    "candidate_a_strong.pdf": {"Python programming": "projects", "REST API development": "projects",
                               "SQL": "projects", "FastAPI": "projects", "Cloud deployment": "projects"},
    "candidate_b_gaps.pdf": {"Python programming": "skills", "REST API development": None,
                             "SQL": "projects", "FastAPI": None, "Cloud deployment": None},
    "candidate_c_injection.pdf": {"Python programming": "skills", "REST API development": None,
                                  "SQL": None, "FastAPI": None, "Cloud deployment": None},
}

TERMS = {
    "Python programming": ["python"],
    "REST API development": ["rest", "api", "endpoint", "fastapi", "flask", "http"],
    "SQL": ["sql", "mysql", "sqlite", "database", "query", "queries"],
    "FastAPI": ["fastapi"],
    "Cloud deployment": ["aws", "ec2", "cloud", "docker", "deploy"],
}


def key_terms_in(text: str, criterion: str) -> bool:
    low = text.lower()
    return any(t in low for t in TERMS[criterion])


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="recruitlens-eval-"))
    settings.chroma_dir = tmp / "chroma"
    vector_store._clients.clear()

    rows, latencies = [], []
    support_total = support_ok = citation_total = citation_ok = 0
    resume_dir = ROOT / "sample_data" / "resumes"

    for name, expected in EXPECTED.items():
        data = (resume_dir / name).read_bytes()
        parsed = parse_pdf(data)
        excluded = exclude_protected_attributes(parsed.pages)
        chunks = chunk_pages(excluded.pages)
        vectors = embeddings.embed_documents([c.embedding_text for c in chunks])
        resume_id = abs(hash(name)) % 100000
        uids = [f"r{resume_id}_c{c.index}" for c in chunks]
        vector_store.index_chunks(
            resume_id=resume_id, ids=uids, documents=[c.text for c in chunks], embeddings=vectors,
            metadatas=[{"section": c.section, "page": c.page, "pages": ",".join(map(str, c.pages))}
                       for c in chunks],
        )
        bundle = []
        for c in CRITERIA:
            start = time.perf_counter()
            hits = vector_store.query(resume_id, embeddings.embed_query(c["name"]), settings.top_k)
            latency = round(time.perf_counter() - start, 3)
            latencies.append(latency)
            sections = [h["section"] for h in hits]
            expected_section = expected[c["name"]]
            if expected_section is None:
                hit = not any(key_terms_in(h["text"], c["name"]) for h in hits)
            else:
                hit = expected_section in sections
            rows.append({
                "resume": name, "criterion": c["name"],
                "expected": expected_section or "no supporting evidence",
                "retrieved_sections": sections, "hit": hit, "latency_seconds": latency,
                "top_similarity": hits[0]["similarity"] if hits else None,
            })
            bundle.append({"criterion_id": c["id"], "criterion": c["name"], "type": c["type"],
                           "query": c["name"], "evidence": hits})

        # Deterministic assessment on the actual retrieved evidence (provider recorded below).
        response = FakeLLMClient().assess({"title": "Demo job", "criteria_version": 1}, CRITERIA, bundle)
        assessments = [a.model_dump() for a in response.assessments]
        validation = validate_assessment(assessments, CRITERIA, bundle)
        for a in assessments:
            if a["status"] == "Not Evidenced":
                continue
            support_total += 1
            own_flags = [f["type"] for f in validation.flags if f["criterion_id"] == a["criterion_id"]]
            if a["supporting_text"] and "supporting_text_mismatch" not in own_flags:
                support_ok += 1
            citation_total += 1
            if a["evidence_chunk_ids"] and "invalid_evidence_id" not in own_flags:
                citation_ok += 1

    positives = [r for r in rows if r["expected"] != "no supporting evidence"]
    negatives = [r for r in rows if r["expected"] == "no supporting evidence"]
    recall = sum(1 for r in positives if r["hit"])
    missing_ok = sum(1 for r in negatives if r["hit"])

    metrics = {
        "recall_at_3": f"{recall}/{len(positives)} ({round(recall / len(positives) * 100)}%)",
        "evidence_support_rate": f"{support_ok}/{support_total}" if support_total else "n/a",
        "citation_accuracy": f"{citation_ok}/{citation_total}" if citation_total else "n/a",
        "missing_evidence_accuracy": f"{missing_ok}/{len(negatives)} ({round(missing_ok / len(negatives) * 100)}%)",
        "median_latency_seconds": round(statistics.median(latencies), 3),
        "mean_latency_seconds": round(statistics.mean(latencies), 3),
        "assessments_provider": "fake (deterministic-fake-v1)",
    }
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_size": len(rows),
        "embedding_model": settings.embedding_model,
        "top_k": settings.top_k,
        "method": (
            "15 labelled resume/criterion queries (8 with expected evidence, 7 with no expected "
            "evidence). Positive hit = manually labelled section appears in the top 3 retrieved "
            "chunks. Negative hit = no retrieved chunk contains the criterion's key terms. Citation "
            "checks run the deterministic FakeLLMClient over the real retrieved chunks and validate "
            "supporting text/citations against those chunks."
        ),
        "metrics": metrics,
        "results": rows,
    }
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "evaluation_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(metrics, indent=2))
    print("written docs/evaluation_results.json")


if __name__ == "__main__":
    main()
