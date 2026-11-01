import asyncio
import json
from types import SimpleNamespace

from backend.llm.provider import GeminiProvider, gemma_json_schema
from backend.memory.models import MemoryExtractionResult


def test_gemma_schema_inlines_references_and_drops_limits():
    schema = gemma_json_schema(MemoryExtractionResult)
    text = json.dumps(schema)

    assert "$ref" not in text and "$defs" not in text
    for limit in ("maxLength", "minLength", "maximum", "minimum", "maxItems"):
        assert limit not in text
    candidate = schema["properties"]["candidates"]["items"]
    assert candidate["properties"]["memory_type"]["enum"][0] == "stable_preference"
    assert "value" in candidate["required"]


class RecordingModels:
    def __init__(self):
        self.configs = {}

    async def generate_content(self, *, model, contents, config):
        self.configs[model] = config
        return SimpleNamespace(parsed=None, text='{"candidates": []}')


def test_only_gemma_models_get_the_simplified_schema():
    models = RecordingModels()
    provider = GeminiProvider(client=SimpleNamespace(aio=SimpleNamespace(models=models)))

    async def run():
        for model in ("gemma-4-26b-a4b-it", "gemini-3.1-flash-lite"):
            await provider.generate_structured(
                model=model,
                contents="hi",
                system_instruction="Extract.",
                response_schema=MemoryExtractionResult,
                temperature=0,
            )

    asyncio.run(run())

    gemma = models.configs["gemma-4-26b-a4b-it"]
    gemini = models.configs["gemini-3.1-flash-lite"]
    assert gemma.response_json_schema == gemma_json_schema(MemoryExtractionResult)
    assert gemma.response_schema is None
    assert gemini.response_schema is MemoryExtractionResult
    assert gemini.response_json_schema is None


def test_reply_from_gemma_is_still_checked_against_the_full_model():
    class TooLong(RecordingModels):
        async def generate_content(self, *, model, contents, config):
            candidate = {
                "memory_type": "interest", "key": "k", "value": "x" * 600,
                "confidence": 1.0, "sensitivity": "low",
            }
            return SimpleNamespace(parsed=None, text=json.dumps({"candidates": [candidate]}))

    provider = GeminiProvider(client=SimpleNamespace(aio=SimpleNamespace(models=TooLong())))
    try:
        asyncio.run(provider.generate_structured(
            model="gemma-4-26b-a4b-it", contents="hi", system_instruction="x",
            response_schema=MemoryExtractionResult, temperature=0,
        ))
    except Exception as exc:
        assert type(exc).__name__ == "InvalidModelOutputError"
    else:
        raise AssertionError("A 600-character value must be rejected.")
