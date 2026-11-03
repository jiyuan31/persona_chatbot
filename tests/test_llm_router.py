import asyncio
from collections import defaultdict
from typing import Any

import pytest
from pydantic import BaseModel

from backend.llm.circuit_breaker import CircuitBreaker
from backend.llm.config import load_gemini_api_keys, load_model_routes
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


def test_task_time_budget_caps_the_whole_request_across_models():
    async def slow_response():
        await asyncio.sleep(0.2)
        return AnswerModel(answer="Too late")

    provider = FakeProvider({
        "primary": [slow_response],
        "second": [slow_response],
        "third": [AnswerModel(answer="Never reached")],
    })
    router = ModelRouter(
        providers={"gemini": provider},
        routes={
            LLMTask.GMMAR_ANALYSIS: [
                model_route("primary", 1, timeout_seconds=0.05),
                model_route("second", 2, timeout_seconds=0.05),
                model_route("third", 3, timeout_seconds=0.05),
            ],
        },
        circuit_breaker=CircuitBreaker(failure_threshold=5, cooldown_seconds=30),
        total_timeout_seconds=1.0,
        task_time_budgets={LLMTask.GMMAR_ANALYSIS: 0.08},
    )

    async def analyse():
        return await router.generate_structured(
            task=LLMTask.GMMAR_ANALYSIS,
            contents="Hello",
            system_instruction="Analyse",
            response_schema=AnswerModel,
        )

    with pytest.raises(AllModelsUnavailableError) as raised:
        asyncio.run(analyse())

    # The first model timed out (0.05s) and the budget ran out during the
    # second, so the third was never tried.
    assert provider.calls == ["primary", "second"]
    assert [attempt.error_code for attempt in raised.value.attempts] == [504]


def test_task_time_budget_leaves_other_tasks_alone():
    async def slow_answer():
        await asyncio.sleep(0.1)
        return AnswerModel(answer="Slow but fine")

    provider = FakeProvider({"primary": [slow_answer]})
    router = ModelRouter(
        providers={"gemini": provider},
        routes={LLMTask.CHAT_RESPONSE: [model_route("primary", 1)]},
        circuit_breaker=CircuitBreaker(failure_threshold=2, cooldown_seconds=30),
        total_timeout_seconds=1.0,
        task_time_budgets={LLMTask.GMMAR_ANALYSIS: 0.01},
    )

    result = asyncio.run(generate(router))

    assert result.value.answer == "Slow but fine"


def test_task_time_budgets_must_be_positive():
    with pytest.raises(ValueError):
        ModelRouter(
            providers={"gemini": FakeProvider({})},
            routes={LLMTask.CHAT_RESPONSE: [model_route("primary", 1)]},
            circuit_breaker=CircuitBreaker(failure_threshold=2, cooldown_seconds=30),
            task_time_budgets={LLMTask.GMMAR_ANALYSIS: 0},
        )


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


def _shared_router(provider, *, timeout_seconds=1.0):
    return ModelRouter(
        providers={"gemini": provider},
        routes={
            task: [model_route("flaky", 1, timeout_seconds=timeout_seconds), model_route("fallback", 2)]
            for task in (LLMTask.SAFETY_CLASSIFICATION, LLMTask.GMMAR_ANALYSIS, LLMTask.CHAT_RESPONSE)
        },
        circuit_breaker=CircuitBreaker(failure_threshold=1, cooldown_seconds=120, shared_across_tasks=True),
    )


def _ask(router, task):
    return router.generate_structured(
        task=task, contents="Hello", system_instruction="Respond", response_schema=AnswerModel
    )


def test_one_overload_skips_the_model_for_every_task_when_shared():
    provider = FakeProvider({
        "flaky": [RetryableLLMError("busy", status_code=503)],
        "fallback": [AnswerModel(answer="Fallback")] * 3,
    })
    router = _shared_router(provider)

    async def run():
        await _ask(router, LLMTask.SAFETY_CLASSIFICATION)
        return await _ask(router, LLMTask.GMMAR_ANALYSIS), await _ask(router, LLMTask.CHAT_RESPONSE)

    analysis, reply = asyncio.run(run())

    # The analysis and the reply go straight to the fallback.
    assert analysis.model == reply.model == "fallback"
    assert len(analysis.attempts) == len(reply.attempts) == 1
    assert provider.calls.count("flaky") == 1


def test_one_timeout_also_skips_the_model_for_every_task_when_shared():
    async def stall():
        await asyncio.sleep(10)

    provider = FakeProvider({"flaky": [stall], "fallback": [AnswerModel(answer="Fallback")] * 2})
    router = _shared_router(provider, timeout_seconds=0.01)

    async def run():
        await _ask(router, LLMTask.CHAT_RESPONSE)
        return await _ask(router, LLMTask.GMMAR_ANALYSIS)

    assert asyncio.run(run()).attempts[0].model == "fallback"
    assert provider.calls.count("flaky") == 1


def test_a_missing_model_is_still_skipped_only_for_its_task():
    breaker = CircuitBreaker(failure_threshold=1, cooldown_seconds=120, shared_across_tasks=True)

    async def run():
        await breaker.open(provider="gemini", model="m", seconds=600, task="safety_classification")
        return (
            await breaker.is_available(provider="gemini", model="m", task="safety_classification"),
            await breaker.is_available(provider="gemini", model="m", task="chat_response"),
        )

    assert asyncio.run(run()) == (False, True)


def test_a_short_retry_after_does_not_shorten_the_cooldown():
    breaker = CircuitBreaker(failure_threshold=1, cooldown_seconds=120)

    async def run():
        await breaker.record_failure(provider="gemini", model="m", cooldown_override=1.0, task="t")
        await asyncio.sleep(0)
        return await breaker.is_available(provider="gemini", model="m", task="t")

    assert asyncio.run(run()) is False


def test_the_app_skips_a_failing_model_for_two_minutes_everywhere():
    from backend.llm import config

    assert config.CIRCUIT_FAILURE_THRESHOLD == 1
    assert config.CIRCUIT_COOLDOWN_SECONDS == 120.0
    assert config.CIRCUIT_SHARED_ACROSS_TASKS is True
    routes = load_model_routes(default_model="m")
    assert {route.timeout_seconds for route in routes[LLMTask.CHAT_RESPONSE]} == {15.0}


class StreamingProvider:
    """Streams a reply: first text after ``first_text`` s, done after ``total`` s."""

    def __init__(self, timings: dict[str, tuple[float, float]]) -> None:
        self.timings = timings
        self.calls: list[str] = []

    async def generate_structured(self, *, model: str, on_text=None, **_kwargs: Any):
        self.calls.append(model)
        first_text, total = self.timings[model]
        await asyncio.sleep(first_text)
        if on_text is not None:
            await on_text("Hello")
        await asyncio.sleep(total - first_text)
        return AnswerModel(answer=model)


def _stream(router, texts):
    async def on_text(text):
        texts.append(text)

    return router.generate_structured(
        task=LLMTask.CHAT_RESPONSE, contents="Hi", system_instruction="Respond",
        response_schema=AnswerModel, on_text=on_text,
    )


def test_a_streamed_reply_that_has_started_may_run_past_the_start_timeout(monkeypatch):
    import backend.llm.router as router_module

    monkeypatch.setattr(router_module, "STREAMING_TIMEOUT_SECONDS", 0.5)
    provider = StreamingProvider({"primary": (0.01, 0.15), "fallback": (0.0, 0.0)})
    router = build_router(provider, [model_route("primary", 1, timeout_seconds=0.05), model_route("fallback", 2)])

    result = asyncio.run(_stream(router, []))

    assert result.model == "primary"  # 0.15 s in all, past the 0.05 s start limit
    assert provider.calls == ["primary"]


def test_a_streamed_reply_that_does_not_start_in_time_falls_back(monkeypatch):
    import backend.llm.router as router_module

    monkeypatch.setattr(router_module, "STREAMING_TIMEOUT_SECONDS", 0.5)
    provider = StreamingProvider({"primary": (0.2, 0.2), "fallback": (0.0, 0.01)})
    router = build_router(provider, [model_route("primary", 1, timeout_seconds=0.05), model_route("fallback", 2)])

    assert asyncio.run(_stream(router, [])).model == "fallback"


def test_a_started_stream_still_stops_at_the_streaming_limit(monkeypatch):
    import backend.llm.router as router_module

    monkeypatch.setattr(router_module, "STREAMING_TIMEOUT_SECONDS", 0.1)
    provider = StreamingProvider({"primary": (0.01, 1.0), "fallback": (0.0, 0.01)})
    router = build_router(provider, [model_route("primary", 1, timeout_seconds=0.05), model_route("fallback", 2)])

    assert asyncio.run(_stream(router, [])).model == "fallback"


def test_a_reply_that_is_not_streamed_has_the_timeout_in_all():
    provider = StreamingProvider({"primary": (0.01, 0.2), "fallback": (0.0, 0.01)})
    router = build_router(provider, [model_route("primary", 1, timeout_seconds=0.05), model_route("fallback", 2)])

    assert asyncio.run(generate(router)).model == "fallback"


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


# Several API keys: one provider per key ("gemini", "gemini_2", ...).


def _clear_route_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_ROUTES_JSON", raising=False)
    for task in LLMTask:
        monkeypatch.delenv(f"LLM_{task.name}_MODELS", raising=False)


def test_api_keys_come_from_both_settings_without_duplicates(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("GEMINI_API_KEY", "key-a")
    monkeypatch.setenv("GEMINI_API_KEYS", " key-b, ,key-a,key-c ")

    assert load_gemini_api_keys() == ["key-a", "key-b", "key-c"]


def test_api_keys_may_be_given_only_as_a_list(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEYS", "key-a,key-b")

    assert load_gemini_api_keys() == ["key-a", "key-b"]


def test_each_model_is_tried_on_every_key_before_the_next_model(
    monkeypatch: pytest.MonkeyPatch,
):
    _clear_route_env(monkeypatch)
    monkeypatch.setenv("LLM_CHAT_RESPONSE_MODELS", "primary,fallback")

    routes = load_model_routes(
        default_model="existing-model",
        providers=["gemini", "gemini_2"],
    )

    assert [
        (route.provider, route.model, route.priority)
        for route in routes[LLMTask.CHAT_RESPONSE]
    ] == [
        ("gemini", "primary", 1),
        ("gemini_2", "primary", 2),
        ("gemini", "fallback", 3),
        ("gemini_2", "fallback", 4),
    ]
    # Still at most three models, however many keys.
    monkeypatch.setenv("LLM_CHAT_RESPONSE_MODELS", "a,b,c,d")
    with pytest.raises(ValueError, match="No more than three models"):
        load_model_routes(default_model="m", providers=["gemini", "gemini_2"])


def test_json_routes_without_a_provider_are_repeated_for_each_key(
    monkeypatch: pytest.MonkeyPatch,
):
    _clear_route_env(monkeypatch)
    monkeypatch.setenv(
        "LLM_ROUTES_JSON",
        '{"chat_response": [{"model": "primary", "timeout_seconds": 5}]}',
    )

    routes = load_model_routes(default_model="m", providers=["gemini", "gemini_2"])

    assert [
        (route.provider, route.timeout_seconds)
        for route in routes[LLMTask.CHAT_RESPONSE]
    ] == [("gemini", 5.0), ("gemini_2", 5.0)]


def test_json_routes_that_name_their_keys_are_used_as_written(
    monkeypatch: pytest.MonkeyPatch,
):
    _clear_route_env(monkeypatch)
    routes_json = ",".join(
        f'{{"provider": "{provider}", "model": "m{index}", "priority": {index}}}'
        for index, provider in enumerate(["gemini_2", "gemini"] * 3, start=1)
    )
    # Three per key: six routes for two keys.
    monkeypatch.setenv("LLM_ROUTES_JSON", f'{{"chat_response": [{routes_json}]}}')

    routes = load_model_routes(default_model="m", providers=["gemini", "gemini_2"])

    assert [route.provider for route in routes[LLMTask.CHAT_RESPONSE]] == [
        "gemini_2", "gemini", "gemini_2", "gemini", "gemini_2", "gemini",
    ]


def _two_key_router(first: FakeProvider, second: FakeProvider) -> ModelRouter:
    return ModelRouter(
        providers={"gemini": first, "gemini_2": second},
        routes={
            LLMTask.CHAT_RESPONSE: [
                ModelRoute(provider="gemini", model="primary", priority=1, timeout_seconds=1.0),
                ModelRoute(provider="gemini_2", model="primary", priority=2, timeout_seconds=1.0),
                ModelRoute(provider="gemini", model="fallback", priority=3, timeout_seconds=1.0),
                ModelRoute(provider="gemini_2", model="fallback", priority=4, timeout_seconds=1.0),
            ],
        },
        circuit_breaker=CircuitBreaker(
            failure_threshold=1,
            cooldown_seconds=120,
            shared_across_tasks=True,
        ),
        total_timeout_seconds=1.0,
    )


def test_a_key_over_its_quota_moves_to_the_same_model_on_the_next_key():
    first = FakeProvider({"primary": [RetryableLLMError("quota", status_code=429)]})
    second = FakeProvider({"primary": [AnswerModel(answer="Second key")] * 2})
    router = _two_key_router(first, second)

    async def run():
        return await generate(router), await generate(router)

    result, later = asyncio.run(run())

    assert (result.provider, result.model) == ("gemini_2", "primary")
    # The first key is skipped while its quota cools down; the model is not.
    assert (later.provider, later.model) == ("gemini_2", "primary")
    assert first.calls == ["primary"]
    assert second.calls == ["primary", "primary"]


@pytest.mark.parametrize("status_code", [503, 504])
def test_an_overloaded_model_is_skipped_on_every_key(status_code: int):
    first = FakeProvider({
        "primary": [RetryableLLMError("busy", status_code=status_code)],
        "fallback": [AnswerModel(answer="Fallback")],
    })
    second = FakeProvider({"primary": [AnswerModel(answer="Must not be used")]})
    router = _two_key_router(first, second)

    result = asyncio.run(generate(router))

    assert (result.provider, result.model) == ("gemini", "fallback")
    assert second.calls == []


def test_a_timed_out_model_is_skipped_on_every_key():
    async def stall():
        await asyncio.sleep(10)

    first = FakeProvider({"primary": [stall], "fallback": [AnswerModel(answer="Fallback")]})
    second = FakeProvider({"primary": [AnswerModel(answer="Must not be used")]})
    router = _two_key_router(first, second)
    for route in router.routes[LLMTask.CHAT_RESPONSE]:
        route.timeout_seconds = 0.01 if route.model == "primary" else 1.0

    result = asyncio.run(generate(router))

    assert (result.provider, result.model) == ("gemini", "fallback")
    assert second.calls == []
