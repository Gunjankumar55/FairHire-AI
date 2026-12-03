"""Read-only evaluation and fairness result endpoints.

Results are produced by the scripts in /scripts and written to docs/*.json. The UI must never
invent metrics, so a missing file is reported honestly as not_run.
"""
import json
from pathlib import Path

from fastapi import APIRouter, Depends

from app.core.config import PROJECT_ROOT
from app.database.models import User
from app.core.security import get_current_user

router = APIRouter(tags=["evaluation"])


def _read(name: str) -> dict:
    path = Path(PROJECT_ROOT) / "docs" / name
    if not path.exists():
        return {"status": "not_run"}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"status": "available", **data}
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {"status": "unreadable"}


@router.get("/evaluation")
def evaluation(user: User = Depends(get_current_user)):
    data = _read("evaluation_results.json")
    if data.get("status") == "available":
        data = {**data, "metrics": dict(data.get("metrics") or {})}
        data["metrics"].pop("recall_at_3", None)
        data["method"] = "Measured on labelled synthetic criteria and their supporting resume sections."
    return data


@router.get("/fairness")
def fairness(user: User = Depends(get_current_user)):
    return _read("fairness_results.json")
