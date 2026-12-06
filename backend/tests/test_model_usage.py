from datetime import datetime, timedelta, timezone

from app.database.models import ModelUsageEvent, ModelUsageLimit
from app.services.model_usage import normalize_provider_usage, usage_summary


def test_usage_normalization_and_period_aggregation(db_session_factory):
    db = db_session_factory()
    try:
        assert normalize_provider_usage(
            {"prompt_token_count": 12, "candidates_token_count": 8, "total_token_count": 20},
            "google",
        ) == {
            "input_tokens": 12,
            "output_tokens": 8,
            "total_tokens": 20,
            "request_count": 1,
        }
        assert normalize_provider_usage({}, "google") is None

        db.add(ModelUsageEvent(
            provider="google",
            model="test-model",
            operation="assessment",
            input_tokens=12,
            output_tokens=8,
            total_tokens=20,
            request_count=2,
        ))
        db.add(ModelUsageEvent(
            provider="google",
            model="test-model",
            operation="assessment",
            input_tokens=100,
            output_tokens=50,
            total_tokens=150,
            request_count=3,
            created_at=datetime.now(timezone.utc) - timedelta(days=40),
        ))
        db.add(ModelUsageLimit(daily_token_limit=15, monthly_token_limit=25))
        db.flush()

        summary = usage_summary(db)

        assert summary["daily"]["total_tokens"] == 20
        assert summary["daily"]["requests"] == 2
        assert summary["daily"]["limit_reached"] is True
        assert summary["monthly"]["total_tokens"] == 20
        assert summary["monthly"]["requests"] == 2
        assert summary["monthly"]["limit_reached"] is False
        assert summary["limits"]["daily_token_limit"] == 15
        assert summary["limits"]["monthly_token_limit"] == 25
        assert summary["limits"]["updated_at"] is not None
    finally:
        db.close()


def test_usage_admin_routes_are_role_gated_and_persist_limits(client, headers_for):
    assert client.get("/admin/llm-usage").status_code == 403

    headers = headers_for("system_admin")
    response = client.put(
        "/admin/llm-usage/limits",
        headers=headers,
        json={"daily_token_limit": 1000, "monthly_token_limit": 10000},
    )
    assert response.status_code == 200
    assert response.json()["limits"]["daily_token_limit"] == 1000
    assert response.json()["limits"]["monthly_token_limit"] == 10000

    read_response = client.get("/admin/llm-usage", headers=headers)
    assert read_response.status_code == 200
    assert read_response.json()["limits"]["monthly_token_limit"] == 10000

    invalid_response = client.put(
        "/admin/llm-usage/limits",
        headers=headers,
        json={"daily_token_limit": -1, "monthly_token_limit": 10000},
    )
    assert invalid_response.status_code == 422
