from types import SimpleNamespace

from app.services.assessment import (
    AssessmentResponse, FailoverLLMClient, GeminiLLMClient, LLMError,
)


def test_unavailable_model_uses_the_next_configured_candidate():
    class Models:
        def __init__(self):
            self.called = []

        def generate_content(self, model, contents, config):
            self.called.append(model)
            if model == "retired-model":
                raise RuntimeError("404 model not found")
            return SimpleNamespace(text='{"assessments":[],"overall_conclusion":"Ready"}')

    client = GeminiLLMClient.__new__(GeminiLLMClient)
    client.model = "retired-model"
    client.primary_model = "retired-model"
    client.model_candidates = ["retired-model", "supported-model"]
    client.attempted_models = []
    client._types = SimpleNamespace(GenerateContentConfig=lambda **kwargs: kwargs)
    client._client = SimpleNamespace(models=Models())

    result = client.assess({}, [], [])

    assert client._client.models.called == ["retired-model", "supported-model"]
    assert client.attempted_models == ["retired-model", "supported-model"]
    assert client.model == "supported-model"
    assert result.overall_conclusion == "Ready"


def test_failover_client_uses_backup_provider_when_primary_fails():
    class Primary:
        provider = "google"
        model = "gemini-primary"
        primary_model = "gemini-primary"
        model_candidates = ["gemini-primary"]
        attempted_models = ["gemini-primary"]

        def assess(self, *args, **kwargs):
            raise LLMError("503 service unavailable")

        def summarize_comparison(self, *args, **kwargs):
            raise LLMError("503 service unavailable")

    class Backup:
        provider = "zai"
        model = "backup-flash"
        primary_model = "backup-flash"
        model_candidates = ["backup-flash"]
        attempted_models = ["backup-flash"]

        def assess(self, *args, **kwargs):
            return AssessmentResponse(
                assessments=[], overall_conclusion="Backup ready", candidate_summary=""
            )

        def summarize_comparison(self, *args, **kwargs):
            return SimpleNamespace(candidate_summaries=[])

    client = FailoverLLMClient(Primary(), Backup())
    result = client.assess({}, [], [])

    assert result.overall_conclusion == "Backup ready"
    assert client.provider == "zai"
    assert client.model == "backup-flash"
    assert client.attempted_models == ["gemini-primary", "backup-flash"]
