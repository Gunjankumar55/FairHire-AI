"""Reusable, versioned job-criteria templates (rubric library).

Only criteria from an approved job can be saved, so a template can never bypass the
hiring-manager approval gate. Saving the same template name again creates a new version.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_roles
from app.database.connection import get_db
from app.database.models import CriteriaTemplate, Job, User
from app.services import audit

router = APIRouter(prefix="/criteria-templates", tags=["criteria-templates"])

TEMPLATE_ROLES = ("recruiter", "hiring_manager")


class TemplateIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=1000)


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _payload(db: Session, template: CriteriaTemplate) -> dict:
    creator = db.get(User, template.created_by) if template.created_by else None
    approver = db.get(User, template.approved_by) if template.approved_by else None
    return {
        "id": template.id,
        "name": template.name,
        "description": template.description,
        "version": template.version,
        "criteria": template.criteria,
        "job_id": template.job_id,
        "created_by": creator.name if creator else None,
        "approved_by": approver.name if approver else None,
        "approved_at": template.approved_at.isoformat() if template.approved_at else None,
        "created_at": template.created_at.isoformat() if template.created_at else None,
    }


@router.get("")
def list_templates(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Every saved template version, newest first. The UI groups them by name."""
    rows = (
        db.query(CriteriaTemplate)
        .order_by(CriteriaTemplate.name.asc(), CriteriaTemplate.version.desc())
        .all()
    )
    return [_payload(db, row) for row in rows]


@router.post("/from-job/{job_id}", status_code=201)
def save_from_job(
    job_id: int,
    payload: TemplateIn,
    user: User = Depends(require_roles(*TEMPLATE_ROLES)),
    db: Session = Depends(get_db),
):
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    if job.approval_status != "approved" or not job.approved_criteria:
        raise _err(
            409,
            "criteria_not_approved",
            "Only an approved criterion set can be saved as a reusable template.",
        )
    name = payload.name.strip()
    latest = (
        db.query(func.max(CriteriaTemplate.version))
        .filter(CriteriaTemplate.name == name)
        .scalar()
    )
    template = CriteriaTemplate(
        name=name,
        description=payload.description.strip(),
        version=(latest or 0) + 1,
        criteria=[
            {
                "name": item.get("name", ""),
                "type": item.get("type", "mandatory"),
                "description": item.get("description", ""),
                "weight": item.get("weight", 1),
            }
            for item in job.approved_criteria
        ],
        job_id=job.id,
        created_by=user.id,
        approved_by=job.approved_by or user.id,
        approved_at=job.approved_at or datetime.now(timezone.utc),
    )
    db.add(template)
    audit.record(
        db,
        user=user,
        action="criteria_template.create",
        entity_type="criteria_template",
        entity_id="",
        detail={"name": name, "version": template.version, "job_id": job.id},
    )
    db.commit()
    db.refresh(template)
    return _payload(db, template)


@router.delete("/{template_id}", status_code=204)
def delete_template(
    template_id: int,
    user: User = Depends(require_roles(*TEMPLATE_ROLES)),
    db: Session = Depends(get_db),
):
    template = db.get(CriteriaTemplate, template_id)
    if not template:
        raise _err(404, "template_not_found", "Criteria template not found.")
    versions = (
        db.query(CriteriaTemplate)
        .filter(CriteriaTemplate.name == template.name)
        .all()
    )
    audit.record(
        db,
        user=user,
        action="criteria_template.delete",
        entity_type="criteria_template",
        entity_id=template.id,
        detail={
            "name": template.name,
            "deleted_versions": sorted(version.version for version in versions),
        },
    )
    for version in versions:
        db.delete(version)
    db.commit()
    return None
