from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Criterion, Job
from app.responsible_ai.criteria_policy import validate_criteria

router = APIRouter(prefix="/jobs", tags=["jobs"])


class CriterionIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    type: Literal["mandatory", "preferred"]
    description: str = Field(default="", max_length=500)


class JobIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=5000)
    criteria: list[CriterionIn] = Field(min_length=3, max_length=5)  # BRD: 3 to 5 criteria


class CriterionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    type: str
    description: str
    weight: float
    job_version: int


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    description: str
    status: str
    version: int
    created_at: datetime
    criteria: list[CriterionOut]


@router.post("", response_model=JobOut, status_code=201)
def create_job(payload: JobIn, db: Session = Depends(get_db)):
    violations = validate_criteria([c.model_dump() for c in payload.criteria])
    if violations:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "criteria_policy_violation",
                "message": "Criteria must be job-related and must not use protected attributes.",
                "violations": violations,
            },
        )
    job = Job(title=payload.title, description=payload.description, status="active", version=1)
    job.criteria = [
        Criterion(name=c.name, type=c.type, description=c.description, job_version=1)
        for c in payload.criteria
    ]
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


@router.get("", response_model=list[JobOut])
def list_jobs(db: Session = Depends(get_db)):
    return db.query(Job).order_by(Job.id.desc()).all()


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail={"code": "job_not_found", "message": "Job not found."})
    return job
