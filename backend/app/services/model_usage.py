"""Provider-reported LLM usage collection and administration summaries."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.database.models import ModelUsageEvent, ModelUsageLimit

_IST = ZoneInfo("Asia/Kolkata")


def _read(value, key: str, default=None):
    return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)


def normalize_provider_usage(metadata, provider: str) -> dict | None:
    if metadata is None:
        return None
    if provider in ("google", "gemini"):
        input_key, output_key, total_key = (
            "prompt_token_count", "candidates_token_count", "total_token_count"
        )
    else:
        input_key, output_key, total_key = "prompt_tokens", "completion_tokens", "total_tokens"
    if isinstance(metadata, dict):
        if not any(key in metadata for key in (input_key, output_key, total_key)):
            return None
    elif not any(hasattr(metadata, key) for key in (input_key, output_key, total_key)):
        return None
    input_tokens = int(_read(metadata, input_key, 0) or 0)
    output_tokens = int(_read(metadata, output_key, 0) or 0)
    total_tokens = int(_read(metadata, total_key, input_tokens + output_tokens) or 0)
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "request_count": 1,
    }


def add_usage(total: dict, usage: dict | None) -> None:
    if not usage:
        return
    for key in ("input_tokens", "output_tokens", "total_tokens", "request_count"):
        total[key] += int(usage.get(key) or 0)


def record_model_usage(
    db: Session,
    *,
    provider: str,
    model: str,
    operation: str,
    usage: dict | None,
    screening_run_id: int | None = None,
) -> None:
    if not usage or int(usage.get("request_count") or 0) < 1:
        return
    db.add(ModelUsageEvent(
        provider=provider,
        model=model or "",
        operation=operation,
        input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
        total_tokens=int(usage.get("total_tokens") or 0),
        request_count=int(usage["request_count"]),
        screening_run_id=screening_run_id,
    ))
    db.flush()


def usage_summary(db: Session) -> dict:
    now = datetime.now(timezone.utc).astimezone(_IST)
    daily_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    monthly_start = daily_start.replace(day=1)
    events = (
        db.query(ModelUsageEvent)
        .filter(
            ModelUsageEvent.created_at >= monthly_start.astimezone(timezone.utc),
            ModelUsageEvent.created_at <= now.astimezone(timezone.utc),
        )
        .all()
    )
    limits = db.get(ModelUsageLimit, 1)
    daily = {
        "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "requests": 0,
    }
    monthly = dict(daily)
    for event in events:
        created_at = event.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        local_time = created_at.astimezone(_IST)
        target = daily if local_time.date() == daily_start.date() else None
        if target is not None:
            target["input_tokens"] += event.input_tokens
            target["output_tokens"] += event.output_tokens
            target["total_tokens"] += event.total_tokens
            target["requests"] += event.request_count
        monthly["input_tokens"] += event.input_tokens
        monthly["output_tokens"] += event.output_tokens
        monthly["total_tokens"] += event.total_tokens
        monthly["requests"] += event.request_count
    daily_limit = limits.daily_token_limit if limits else 0
    monthly_limit = limits.monthly_token_limit if limits else 0
    daily.update({
        "limit": daily_limit,
        "limit_reached": bool(daily_limit and daily["total_tokens"] >= daily_limit),
    })
    monthly.update({
        "limit": monthly_limit,
        "limit_reached": bool(monthly_limit and monthly["total_tokens"] >= monthly_limit),
    })
    return {
        "timezone": "Asia/Kolkata",
        "generated_at": now.isoformat(),
        "daily": daily,
        "monthly": monthly,
        "limits": {
            "daily_token_limit": daily_limit,
            "monthly_token_limit": monthly_limit,
            "updated_at": limits.updated_at.isoformat() if limits and limits.updated_at else None,
        },
    }
