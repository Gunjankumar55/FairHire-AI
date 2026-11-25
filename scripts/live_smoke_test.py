"""Live smoke test for the full stack (real embeddings, Presidio, LangGraph, Gemini).

Run from the project root with a Gemini key configured:
    .venv\\Scripts\\python.exe scripts\\live_smoke_test.py

Uses a temporary SQLite DB, temporary Chroma index and a temporary checkpoint DB, so it never
touches demo data. It makes exactly one Gemini assessment call per resume.
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.database.connection import Base, seed_demo_users  # noqa: E402
from app.database.models import Candidate, Criterion, Job, Resume, User  # noqa: E402
from app.graph.workflow import build_workflow  # noqa: E402
from app.services.pdf_parser import parse_pdf  # noqa: E402

import os  # noqa: E402

provider = sys.argv[1] if len(sys.argv) > 1 else "fake"
if provider == "google" and not (settings.gemini_api_key or os.getenv("GOOGLE_API_KEY")):
    raise SystemExit("No Gemini API key found (GEMINI_API_KEY / GOOGLE_API_KEY).")
settings.llm_provider = provider

tmp = Path(tempfile.mkdtemp(prefix="fairhire-live-"))
settings.chroma_dir = tmp / "chroma"
settings.upload_dir = tmp / "uploads"
settings.upload_dir.mkdir(parents=True)
settings.checkpoint_db = tmp / "checkpoints.db"
settings.pii_engine = "presidio"

engine = create_engine(f"sqlite:///{(tmp / 'live.db').as_posix()}",
                       connect_args={"check_same_thread": False})
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine, autoflush=False)
db = Session()
seed_demo_users(db)
manager = db.query(User).filter(User.role == "hiring_manager").first()
recruiter = db.query(User).filter(User.role == "recruiter").first()

criteria_spec = [
    ("Python programming", "mandatory", "Build backend services in Python.", 1.0),
    ("REST API development", "mandatory", "Design and implement HTTP APIs.", 1.0),
    ("SQL", "mandatory", "Write queries and design schemas.", 1.0),
    ("FastAPI", "preferred", "Use FastAPI to build services.", 0.5),
    ("Cloud deployment", "preferred", "Deploy applications to a cloud environment.", 0.5),
]
job = Job(title="Junior Python Backend Developer",
          description="Build and maintain backend services.", version=1,
          approval_status="approved", approved_by=manager.id)
job.criteria = [Criterion(name=n, type=t, description=d, weight=w, job_version=1)
                for n, t, d, w in criteria_spec]
db.add(job)
db.commit()
db.refresh(job)
job.approved_criteria = [{"id": c.id, "name": c.name, "type": c.type, "weight": c.weight} for c in job.criteria]
db.commit()

data = (ROOT / "sample_data" / "resumes" / "python_backend_developer_strong.pdf").read_bytes()
parsed = parse_pdf(data)
candidate = Candidate(display_name="Candidate A (synthetic)")
resume = Resume(candidate=candidate, original_filename="python_backend_developer_strong.pdf",
                stored_path=str(tmp / "a.pdf"), sha256="0" * 64, page_count=parsed.page_count,
                extracted_text=parsed.full_text, pages=parsed.pages, sections=parsed.sections,
                injection_flags=[], parse_status="parsed")
db.add(resume)
db.commit()
db.refresh(resume)

criteria = [{"id": c.id, "name": c.name, "type": c.type, "description": c.description,
             "weight": c.weight, "job_version": 1} for c in job.criteria]
state = {
    "screening_run_id": 1, "correlation_id": "corr-live-smoke",
    "job": {"id": job.id, "title": job.title, "description": job.description, "criteria_version": 1},
    "criteria": criteria, "criteria_version": 1, "resume_id": resume.id,
    "candidate_reference": "CAND-001", "reanalysis_count": 0, "timings": {}, "errors": [],
}
config = {"configurable": {"thread_id": "live-smoke-1"}}
graph = build_workflow(db)
result = graph.invoke(state, config)
snapshot = graph.get_state(config)
print("ERRORS:", result.get("errors"))
print("INTERRUPTED:", bool(snapshot.next), "next:", snapshot.next)
for a in result.get("assessments", []):
    print(f"- {a['criterion_id']} {a['status']} conf={a['confidence']} "
          f"ids={a['evidence_chunk_ids']} text={a['supporting_text'][:90]!r}")
print("VALIDATION:", json.dumps(result.get("validation"), indent=2)[:1200])
print("COVERAGE:", result.get("evidence_coverage", {}).get("percentage"))
print("PRIVACY:", json.dumps(result.get("privacy"), indent=2)[:600])
print("LLM:", result.get("llm_metadata"))
print("TIMINGS:", result.get("timings"))

decision = {"action": "accept", "final_decision": "interview",
            "rationale": "Live smoke test: evidence and citations inspected.",
            "reviewer_id": recruiter.id, "reviewer_name": recruiter.name, "reviewer_role": recruiter.role}
from langgraph.types import Command  # noqa: E402

final = graph.invoke(Command(resume=decision), config)
print("FINAL STATUS:", final.get("workflow_status"))
print("REPORT DECISION:", final.get("report", {}).get("human_decision", {}).get("final_decision"))
print("REPORT KEYS:", sorted(final.get("report", {}).keys()))
