from tests.helpers import SAMPLE_RESUME, make_pdf
from tests.test_api import GOOD_JOB


def _setup(client):
    job = client.post("/jobs", json=GOOD_JOB).json()
    resume = client.post("/resumes/upload",
                         files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")}).json()
    return job, resume


def test_index_then_chunks(client):
    _, resume = _setup(client)
    r = client.post(f"/rag/index/{resume['id']}")
    assert r.status_code == 200 and r.json()["chunks_indexed"] == 3
    chunks = client.get(f"/rag/chunks/{resume['id']}").json()
    assert {c["section"] for c in chunks} == {"skills", "projects", "education"}
    assert all("Aarav" not in c["text"] for c in chunks)  # header not indexed


def test_index_excludes_protected_attributes(client):
    """BRD 5.5 applies to the standalone indexing API too, not only the screening node."""
    resume = client.post(
        "/resumes/upload",
        files={"file": ("p.pdf", make_pdf([
            SAMPLE_RESUME + "\nGender: Female\nMarital status: Single"
        ]), "application/pdf")},
    ).json()
    response = client.post(f"/rag/index/{resume['id']}")
    assert response.status_code == 200, response.text
    assert response.json()["privacy"]["lines_removed"] >= 2
    chunks = client.get(f"/rag/chunks/{resume['id']}").json()
    combined = " ".join(chunk["text"] for chunk in chunks)
    assert "Female" not in combined
    assert "Marital" not in combined


def test_evidence_top3_with_provenance(client):
    job, resume = _setup(client)
    client.post(f"/rag/index/{resume['id']}")
    body = client.get("/rag/evidence", params={"resume_id": resume["id"], "job_id": job["id"]}).json()
    assert body["job_version"] == "1.0" and len(body["results"]) == 5
    rest = next(x for x in body["results"] if x["criterion"] == "REST API development")
    assert len(rest["evidence"]) <= 3
    assert rest["candidate_count"] >= len(rest["evidence"])
    assert len(rest["candidate_evidence"]) >= len(rest["evidence"])
    top = rest["evidence"][0]
    assert "REST" in top["text"] and top["section"] == "projects" and top["page"] == 1
    fastapi = next(x for x in body["results"] if x["criterion"] == "FastAPI")
    assert any("FastAPI" in e["text"] for e in fastapi["evidence"])


def test_missing_skill_still_returns_chunks_but_nothing_relevant_on_top(client):
    job, resume = _setup(client)
    client.post(f"/rag/index/{resume['id']}")
    body = client.get("/rag/evidence", params={"resume_id": resume["id"], "job_id": job["id"]}).json()
    cloud = next(x for x in body["results"] if x["criterion"] == "Cloud deployment")
    # the resume says "Deployed the application on AWS": weak word overlap, similarity must be low
    assert cloud["best_similarity"] < 0.6


def test_evidence_before_indexing_is_409(client):
    job, resume = _setup(client)
    r = client.get("/rag/evidence", params={"resume_id": resume["id"], "job_id": job["id"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_indexed"


def test_unknown_resume_404(client):
    assert client.post("/rag/index/999").status_code == 404


def test_reindex_replaces_old_chunks(client):
    _, resume = _setup(client)
    client.post(f"/rag/index/{resume['id']}")
    client.post(f"/rag/index/{resume['id']}")
    assert len(client.get(f"/rag/chunks/{resume['id']}").json()) == 3
