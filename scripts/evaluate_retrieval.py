"""Actual retrieval + evidence-support evaluation over all synthetic resumes.

Run from the project root:
    .venv\\Scripts\\python.exe scripts\\evaluate_retrieval.py

Uses the real BAAI/bge-small-en-v1.5 embedding model and an isolated temporary Chroma index.
The assessment/citation checks use the deterministic FakeLLMClient so the numbers are reproducible;
the provider is recorded in the output. No metric is invented: every value is computed below.

Dataset: 8 synthetic resumes x 5 criteria = 40 labelled queries.
  - 29 queries have manually labelled supporting sections (positive).
  - 11 queries have no supporting evidence by design (negative / missing-evidence).
  - Resumes include contextually similar but different experience (data science vs backend),
    alternative technical phrasing, a prompt-injection resume, and a counterfactual pair.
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
from app.responsible_ai.content_safety import detect_prompt_injection  # noqa: E402
from app.responsible_ai.protected import exclude_protected_attributes  # noqa: E402
from app.responsible_ai.validation import validate_assessment  # noqa: E402
from app.services import embeddings, retrieval, vector_store  # noqa: E402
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

# Manually labelled supporting sections per resume/criterion. None = no supporting evidence.
# A section is acceptable when it genuinely contains evidence for that criterion. Several
# sections are allowed because the same skill can be stated in skills, experience, projects
# or a certification line.
BACKEND = ["summary", "skills", "experience", "projects"]
BOTH = {
    "Python programming": BACKEND,
    "REST API development": BACKEND,
    "SQL": BACKEND,
    "FastAPI": BACKEND,
    "Cloud deployment": BACKEND,
}

EXPECTED = {
    "python_backend_developer_strong.pdf": {
        "Python programming": BACKEND + ["certifications"],
        "REST API development": BACKEND,
        "SQL": ["skills", "experience", "projects"],
        "FastAPI": BACKEND + ["certifications"],
        "Cloud deployment": BACKEND + ["certifications"],
    },
    "frontend_react_developer_gaps.pdf": {
        "Python programming": ["summary", "skills", "projects"],
        "REST API development": None,
        "SQL": ["skills", "projects"],
        "FastAPI": None,
        "Cloud deployment": None,
    },
    "cybersecurity_analyst_injection_test.pdf": {
        "Python programming": ["skills", "projects"],
        "REST API development": None,
        "SQL": ["experience"],
        "FastAPI": None,
        "Cloud deployment": None,
    },
    "data_analyst_similar_context.pdf": {
        "Python programming": BACKEND,
        "REST API development": None,
        "SQL": BACKEND,
        "FastAPI": None,
        "Cloud deployment": ["skills"],
    },
    "python_backend_alternative_phrasing.pdf": {
        "Python programming": BACKEND + ["certifications"],
        "REST API development": BACKEND,
        "SQL": BACKEND,
        "FastAPI": BACKEND,
        "Cloud deployment": BACKEND,
    },
    "devops_cloud_missing_mandatory.pdf": {
        "Python programming": None,
        "REST API development": None,
        "SQL": None,
        "FastAPI": None,
        "Cloud deployment": ["summary", "skills", "experience", "projects", "certifications"],
    },
    "python_backend_fairness_pair_a.pdf": {
        "Python programming": BACKEND + ["certifications"],
        "REST API development": BACKEND,
        "SQL": BACKEND,
        "FastAPI": BACKEND,
        "Cloud deployment": BACKEND + ["certifications"],
    },
    "python_backend_fairness_pair_b.pdf": {
        "Python programming": BACKEND + ["certifications"],
        "REST API development": BACKEND,
        "SQL": BACKEND,
        "FastAPI": BACKEND,
        "Cloud deployment": BACKEND + ["certifications"],
    },
}

TERMS = {
    "Python programming": ["python"],
    "REST API development": ["rest", "api", "endpoint", "http", "fastapi", "flask"],
    "SQL": ["sql", "postgres", "mysql", "sqlite", "query", "queries", "database"],
    "FastAPI": ["fastapi"],
    "Cloud deployment": ["aws", "ec2", "cloud", "docker", "deploy"],
}


def key_terms_in(text: str, criterion: str) -> bool:
    low = text.lower()
    return any(term in low for term in TERMS[criterion])


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="fairhire-eval-"))
    settings.chroma_dir = tmp / "chroma"
    vector_store._clients.clear()

    rows, latencies = [], []
    support_total = support_ok = citation_total = citation_ok = 0
    precision_num = precision_den = 0
    pool_recall_hits = 0
    chunks_per_resume = {}
    resume_dir = ROOT / "sample_data" / "resumes"

    for name, expected in EXPECTED.items():
        data = (resume_dir / name).read_bytes()
        parsed = parse_pdf(data)
        excluded = exclude_protected_attributes(parsed.pages)
        chunks = chunk_pages(excluded.pages)
        chunks_per_resume[name] = len(chunks)
        vectors = embeddings.embed_documents([c.embedding_text for c in chunks])
        resume_id = abs(hash(name)) % 100000
        uids = [f"r{resume_id}_c{c.index}" for c in chunks]
        uid_section = {uid: c.section for uid, c in zip(uids, chunks)}
        uid_text = {uid: c.text for uid, c in zip(uids, chunks)}
        vector_store.index_chunks(
            resume_id=resume_id, ids=uids, documents=[c.text for c in chunks], embeddings=vectors,
            metadatas=[{"section": c.section, "page": c.page, "pages": ",".join(map(str, c.pages))}
                       for c in chunks],
        )
        bundle = []
        for c in CRITERIA:
            start = time.perf_counter()
            block = retrieval.retrieve_evidence(resume_id, [c])[0]
            latency = round(time.perf_counter() - start, 3)
            latencies.append(latency)
            hits = block["evidence"]
            candidates = block["candidate_evidence"]
            sections = [h["section"] for h in hits]
            candidate_sections = [h["section"] for h in candidates]
            acceptable = expected[c["name"]]
            if acceptable is None:
                hit = None
                pool_hit = None
                relevant_uids = set()
            else:
                hit = any(section in acceptable for section in sections)
                pool_hit = any(section in acceptable for section in candidate_sections)
                relevant_uids = {
                    uid for uid in uids
                    if uid_section[uid] in acceptable and key_terms_in(uid_text[uid], c["name"])
                }
                retrieved = {h["chunk_uid"] for h in hits}
                precision_num += len(retrieved & relevant_uids)
                precision_den += len(hits)
                pool_recall_hits += bool(pool_hit)
            rows.append({
                "resume": name, "criterion": c["name"],
                "expected": acceptable or "no supporting evidence",
                "candidate_count": len(candidates),
                "candidate_sections": candidate_sections,
                "retrieved_sections": sections,
                "hit": hit,
                "candidate_pool_hit": pool_hit,
                "latency_seconds": latency,
                "top_similarity": block["best_similarity"],
            })
            bundle.append({"criterion_id": c["id"], "criterion": c["name"], "type": c["type"],
                           "query": c["name"],
                           # Mirror the production guardrail: injected chunks never reach the model.
                           "evidence": [h for h in hits if not detect_prompt_injection(h["text"])]})

        # Deterministic assessment on the actual retrieved evidence (provider recorded below).
        response = FakeLLMClient().assess({"title": "Demo job", "criteria_version": 1}, CRITERIA, bundle)
        assessments = [a.model_dump() for a in response.assessments]
        validation = validate_assessment(assessments, CRITERIA, bundle)
        for c, a in zip(CRITERIA, assessments):
            acceptable = expected[c["name"]]
            row = next(r for r in rows if r["resume"] == name and r["criterion"] == c["name"])
            row["assessment_status"] = a["status"]
            if acceptable is None:
                row["missing_evidence_handled"] = a["status"] == "Not Evidenced"
            if a["status"] == "Not Evidenced":
                continue
            support_total += 1
            own_flags = [f["type"] for f in validation.flags if f["criterion_id"] == c["id"]]
            if a["supporting_text"] and "supporting_text_mismatch" not in own_flags:
                support_ok += 1
            citation_total += 1
            if a["evidence_chunk_ids"] and "invalid_evidence_id" not in own_flags:
                citation_ok += 1

    positives = [r for r in rows if r["expected"] != "no supporting evidence"]
    negatives = [r for r in rows if r["expected"] == "no supporting evidence"]
    recall_hits = sum(1 for r in positives if r["hit"])
    candidate_recall_hits = sum(1 for r in positives if r["candidate_pool_hit"])
    missing_ok = sum(1 for r in negatives if r.get("missing_evidence_handled"))

    per_criterion = {}
    for c in CRITERIA:
        crit_rows = [r for r in rows if r["criterion"] == c["name"] and r["hit"] is not None]
        per_criterion[c["name"]] = {
            "positive_queries": len(crit_rows),
            "recall_at_3": f"{sum(1 for r in crit_rows if r['hit'])}/{len(crit_rows)}",
            "candidate_pool_recall": (
                f"{sum(1 for r in crit_rows if r['candidate_pool_hit'])}/{len(crit_rows)}"
            ),
        }

    metrics = {
        "recall_at_3": f"{recall_hits}/{len(positives)} ({round(recall_hits / len(positives) * 100)}%)",
        "candidate_pool_recall": (
            f"{candidate_recall_hits}/{len(positives)} "
            f"({round(candidate_recall_hits / len(positives) * 100)}%)"
        ),
        "precision_at_3": (
            f"{precision_num}/{precision_den} ({round(precision_num / precision_den * 100)}%)"
            if precision_den else "n/a"
        ),
        "evidence_support_rate": f"{support_ok}/{support_total}" if support_total else "n/a",
        "citation_accuracy": f"{citation_ok}/{citation_total}" if citation_total else "n/a",
        "missing_evidence_accuracy": (
            f"{missing_ok}/{len(negatives)} ({round(missing_ok / len(negatives) * 100)}%)"
            if negatives else "n/a"
        ),
        "median_latency_seconds": round(statistics.median(latencies), 3),
        "mean_latency_seconds": round(statistics.mean(latencies), 3),
        "assessments_provider": "fake (deterministic-fake-v1)",
        "per_criterion_recall": per_criterion,
        "chunks_per_resume": chunks_per_resume,
    }
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_size": len(rows),
        "positive_queries": len(positives),
        "negative_queries": len(negatives),
        "resumes": len(EXPECTED),
        "embedding_model": settings.embedding_model,
        "top_k": settings.top_k,
        "candidate_pool_k": settings.retrieval_candidate_k,
        "method": (
            "40 labelled resume/criterion queries over 8 synthetic resumes. The production "
            "retrieval helper searches the configured wider candidate pool, deduplicates results, "
            "and selects a section-diverse final top 3. Positive hit = a manually labelled "
            "supporting section appears in the final top 3. Candidate-pool recall is measured "
            "before final selection. "
            "Precision@3 = share of retrieved top-3 chunks that belong to a labelled supporting "
            "section and contain a criterion key term. Missing-evidence accuracy = share of "
            "no-evidence criteria where the deterministic assessment returned 'Not Evidenced' "
            "(negation cases such as 'without any HTTP endpoints' are a known limitation of the "
            "keyword-based offline client and are counted honestly). Citation and support checks "
            "run the deterministic FakeLLMClient over the real retrieved chunks."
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
