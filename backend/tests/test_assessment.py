from types import SimpleNamespace

from app.services.assessment import GeminiLLMClient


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
