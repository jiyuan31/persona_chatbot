import asyncio
from collections import defaultdict
from typing import Any

import pytest
from pydantic import BaseModel

from backend.llm.circuit_breaker import CircuitBreaker
from backend.llm.config import load_model_routes
from backend.llm.models import LLMTask, ModelRoute
from backend.llm.provider import (
    InvalidModelOutputError,
    NonRetryableLLMError,
    RetryableLLMError,
    translate_provider_error,
)
from backend.llm.router import AllModelsUnavailableError, ModelRouter


class AnswerModel(BaseModel):
    answer: str


class FakeProvider:
    def __init__(self, outcomes: dict[str, list[Any]]) -> None:
        self.outcomes = defaultdict(list, outcomes)
        self.calls: list[str] = []

    async def generate_structured(self, *, model: str, **_kwargs: Any):
        self.calls.append(model)
        outcome = self.outcomes[model].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        if callable(outcome):
            return await outcome()
        return outcome

    async def generate_text(self, *, model: str, **_kwargs: Any):
        self.calls.append(model)
        outcome = self.outcomes[model].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def build_router(
    provider: FakeProvider,
    routes: list[ModelRoute],
    *,
    task: LLMTask = LLMTask.CHAT_RESPONSE,
    failure_threshold: int = 2,
    total_timeout_seconds: float = 1.0,
) -> ModelRouter:
    return ModelRouter(
        providers={"gemini": provider},
        routes={task: routes},
        circuit_breaker=CircuitBreaker(
            failure_threshold=failure_threshold,
            cooldown_seconds=30,
        ),
        total_timeout_seconds=total_timeout_seconds,
    )


def model_route(
    model: str,
    priority: int,
    *,
    timeout_seconds: float = 1.0,
    capabilities: set[str] | None = None,
) -> ModelRoute:
    return ModelRoute(
        model=model,
        priority=priority,
        timeout_seconds=timeout_seconds,
        capabilities=capabilities or {"text", "structured_output"},
    )


def generate(router: ModelRouter):
    return router.generate_structured(
        task=LLMTask.CHAT_RESPONSE,
        contents="Hello",
        system_instruction="Respond",
        response_schema=AnswerModel,
    )


@pytest.mark.parametrize(
    ("status_code", "expected_error"),
    [
        (429, RetryableLLMError),
        (500, RetryableLLMError),
        (503, RetryableLLMError),
        (504, RetryableLLMError),
        (400, NonRetryableLLMError),
        (401, NonRetryableLLMError),
        (403, NonRetryableLLMError),
    ],
)
def test_provider_http_errors_are_classified(
    status_code: int,
    expected_error: type[Exception],
):
    class ProviderError(Exception):
        def __init__(self, status_code: int):
            self.status_code = status_code

    error = ProviderError(status_code)

    assert isinstance(translate_provider_error(error), expected_error)


def test_primary_model_succeeds_without_fallback():
    provider = FakeProvider({
        "primary": [AnswerModel(answer="Hi")],
        "fallback": [AnswerModel(answer="Fallback")],
    })
    router = build_router(
        provider,
        [model_route("primary", 1), model_route("fallback", 2)],
    )

    result = asyncio.run(generate(router))

    assert result.model == "primary"
    assert result.value.answer == "Hi"
    assert len(result.attempts) == 1
    assert provider.calls == ["primary"]


def test_retryable_failure_uses_fallback_route():
    provider = FakeProvider({
        "primary": [RetryableLLMError("busy", status_code=429)],
        "fallback": [AnswerModel(answer="Fallback")],
    })
    router = build_router(
        provider,
        [model_route("primary", 1), model_route("fallback", 2)],
    )

    result = asyncio.run(generate(router))

    assert result.model == "fallback"
    assert result.value.answer == "Fallback"
    assert [attempt.succeeded for attempt in result.attempts] == [False, True]
    assert provider.calls == ["primary", "fallback"]


def test_long_retry_after_skips_to_fallback():
    provider = FakeProvider({
        "primary": [
            RetryableLLMError(
                "busy",
                status_code=429,
                retry_after_seconds=10,
            )
        ],
        "fallback": [AnswerModel(answer="Fallback")],
    })
    primary = model_route("primary", 1)
    primary.maximum_attempts = 2
    router = build_router(
        provider,
        [primary, model_route("fallback", 2)],
    )

    result = asyncio.run(generate(router))

    assert result.model == "fallback"
    assert provider.calls == ["primary", "fallback"]


def test_non_retryable_failure_does_not_try_fallback():
    provider = FakeProvider({
        "primary": [NonRetryableLLMError("unauthorized", status_code=401)],
        "fallback": [AnswerModel(answer="Must not be used")],
    })
    router = build_router(
        provider,
        [model_route("primary", 1), model_route("fallback", 2)],
    )

    with pytest.raises(NonRetryableLLMError):
        asyncio.run(generate(router))

    assert provider.calls == ["primary"]


def test_missing_model_uses_fallback_and_is_then_skipped():
    provider = FakeProvider({
        "retired": [NonRetryableLLMError("no longer available", status_code=404)],
        "fallback": [AnswerModel(answer="Fallback"), AnswerModel(answer="Fallback")],
    })
    router = build_router(
        provider,
        [model_route("retired", 1), model_route("fallback", 2)],
    )

    async def generate_twice():
        return await generate(router), await generate(router)

    first, second = asyncio.run(generate_twice())

    assert first.model == second.model == "fallback"
    assert [attempt.error_code for attempt in first.attempts] == [404, None]
    # Not asked again: it would only answer 404 again.
    assert provider.calls == ["retired", "fallback", "fallback"]


def test_only_missing_models_end_as_all_unavailable():
    provider = FakeProvider({
        "retired": [NonRetryableLLMError("no longer available", status_code=404)],
    })
    router = build_router(provider, [model_route("retired", 1)])

    with pytest.raises(AllModelsUnavailableError):
        asyncio.run(generate(router))


def test_invalid_structured_output_does_not_try_fallback():
    provider = FakeProvider({
        "primary": [InvalidModelOutputError("invalid schema")],
        "fallback": [AnswerModel(answer="Must not be used")],
    })
    router = build_router(
        provider,
        [model_route("primary", 1), model_route("fallback", 2)],
    )

    with pytest.raises(InvalidModelOutputError):
        asyncio.run(generate(router))

    assert provider.calls == ["primary"]


def test_timed_out_model_uses_fallback_route():
    async def slow_response():
        await asyncio.sleep(0.05)
        return AnswerModel(answer="Too late")

    provider = FakeProvider({
        "primary": [slow_response],
        "fallback": [AnswerModel(answer="Fallback")],
    })
    router = build_router(
        provider,
        [
            model_route("primary", 1, timeout_seconds=0.01),
            model_route("fallback", 2),
        ],
    )

    result = asyncio.run(generate(router))

    assert result.model == "fallback"
    assert [attempt.error_code for attempt in result.attempts] == [504, None]


def test_route_limits_per_model_concurrency():
    active_requests = 0
    maximum_active_requests = 0

    async def slow_response():
        nonlocal active_requests, maximum_active_requests
        active_requests += 1
        maximum_active_requests = max(
            maximum_active_requests,
            active_requests,
        )
        await asyncio.sleep(0.02)
        active_requests -= 1
        return AnswerModel(answer="Done")

    provider = FakeProvider({"primary": [slow_response, slow_response]})
    route = model_route("primary", 1)
    route.maximum_concurrency = 1
    router = build_router(provider, [route])

    async def make_concurrent_requests():
        await asyncio.gather(generate(router), generate(router))

    asyncio.run(make_concurrent_requests())

    assert maximum_active_requests == 1


def test_circuit_breaker_skips_repeatedly_failing_model():
    provider = FakeProvider({
        "primary": [
            RetryableLLMError("busy", status_code=503),
            RetryableLLMError("busy", status_code=503),
        ],
        "fallback": [
            AnswerModel(answer="Fallback"),
            AnswerModel(answer="Fallback"),
            AnswerModel(answer="Fallback"),
        ],
    })
    router = build_router(
        provider,
        [model_route("primary", 1), model_route("fallback", 2)],
    )

    async def generate_three_requests():
        first_result = await generate(router)
        second_result = await generate(router)
        third_result = await generate(router)
        return first_result, second_result, third_result

    first, second, third = asyncio.run(generate_three_requests())

    assert first.model == second.model == third.model == "fallback"
    assert len(first.attempts) == len(second.attempts) == 2
    assert len(third.attempts) == 1
    assert provider.calls.count("primary") == 2


def test_circuit_breaker_counts_each_task_separately():
    # Safety and analysis failing on the same model at once used to open
    # its circuit for every task.
    provider = FakeProvider({
        "shared": [
            RetryableLLMError("busy", status_code=503),
            RetryableLLMError("busy", status_code=503),
            AnswerModel(answer="Shared"),
        ],
        "fallback": [AnswerModel(answer="Fallback"), AnswerModel(answer="Fallback")],
    })
    router = ModelRouter(
        providers={"gemini": provider},
        routes={
            task: [model_route("shared", 1), model_route("fallback", 2)]
            for task in (LLMTask.SAFETY_CLASSIFICATION, LLMTask.GMMAR_ANALYSIS, LLMTask.MEMORY_EXTRACTION)
        },
        circuit_breaker=CircuitBreaker(failure_threshold=2, cooldown_seconds=30),
    )

    def ask(task):
        return router.generate_structured(
            task=task, contents="Hello", system_instruction="Respond", response_schema=AnswerModel
        )

    async def run():
        await asyncio.gather(ask(LLMTask.SAFETY_CLASSIFICATION), ask(LLMTask.GMMAR_ANALYSIS))
        return await ask(LLMTask.MEMORY_EXTRACTION)

    memory = asyncio.run(run())

    assert memory.model == "shared"


def test_audio_requests_require_an_audio_capable_route():
    provider = FakeProvider({"audio-model": ["transcribed words"]})
    router = build_router(
        provider,
        [
            model_route(
                "audio-model",
                1,
                capabilities={"text", "audio"},
            )
        ],
        task=LLMTask.AUDIO_TRANSCRIPTION,
    )

    result = asyncio.run(
        router.generate_text(
            task=LLMTask.AUDIO_TRANSCRIPTION,
            contents="audio input",
            required_capabilities={"text", "audio"},
        )
    )

    assert result.model == "audio-model"
    assert result.value == "transcribed words"


def test_default_routes_keep_the_existing_model_and_audio_capability(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("LLM_ROUTES_JSON", raising=False)
    # Ignore any per-task model lists from the developer's .env.
    for task in LLMTask:
        monkeypatch.delenv(f"LLM_{task.name}_MODELS", raising=False)
    monkeypatch.setenv("LLM_CHAT_RESPONSE_MODELS", "primary,fallback")
    monkeypatch.setenv("LLM_AUDIO_TRANSCRIPTION_MODELS", "audio-model")

    routes = load_model_routes(default_model="existing-model")

    assert [route.model for route in routes[LLMTask.CHAT_RESPONSE]] == [
        "primary",
        "fallback",
    ]
    assert routes[LLMTask.SAFETY_CLASSIFICATION][0].model == "existing-model"
    assert routes[LLMTask.AUDIO_TRANSCRIPTION][0].capabilities == {
        "text",
        "audio",
    }


def test_json_routes_override_only_the_configured_task(
    monkeypatch: pytest.MonkeyPatch,
):
    # Per-task overrides from a developer's .env must not leak into this test.
    for task in LLMTask:
        monkeypatch.delenv(f"LLM_{task.name}_MODELS", raising=False)
    monkeypatch.setenv(
        "LLM_ROUTES_JSON",
        (
            '{"chat_response": ['
            '{"model": "primary", "priority": 1},'
            '{"model": "fallback", "priority": 2}]}'
        ),
    )

    routes = load_model_routes(default_model="existing-model")

    assert [route.model for route in routes[LLMTask.CHAT_RESPONSE]] == [
        "primary",
        "fallback",
    ]
    assert routes[LLMTask.GMMAR_ANALYSIS][0].model == "existing-model"


def test_route_configuration_is_limited_to_three_models(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("LLM_ROUTES_JSON", raising=False)
    monkeypatch.setenv(
        "LLM_CHAT_RESPONSE_MODELS",
        "primary,secondary,tertiary,quaternary",
    )

    with pytest.raises(ValueError, match="No more than three models"):
        load_model_routes(default_model="existing-model")
