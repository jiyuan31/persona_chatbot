"""Model reliability counts: what the router reports after each request
(ModelCallSummary), saving it (backend/llm/usage.py) and the report
(backend/llm/report.py)."""

import asyncio
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import backend.database.session as database_session
from backend.database.base import Base
from backend.database.models import ModelCall
from backend.llm import usage
from backend.llm.circuit_breaker import CircuitBreaker
from backend.llm.models import LLMTask, ModelRoute
from backend.llm.provider import NonRetryableLLMError, RetryableLLMError
from backend.llm.report import CallRecord, format_report, summarize
from backend.llm.router import AllModelsUnavailableError, ModelCallSummary, ModelRouter


class Answer(BaseModel):
    answer: str


class Provider:
    def __init__(self, outcomes: dict[str, list[Any]]) -> None:
        self.outcomes = defaultdict(list, outcomes)

    async def generate_structured(self, *, model: str, **_kwargs: Any):
        outcome = self.outcomes[model].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def two_key_router(first: Provider, second: Provider, heard: list[ModelCallSummary], **kwargs) -> ModelRouter:
    route = lambda provider, model, priority: ModelRoute(  # noqa: E731
        provider=provider, model=model, priority=priority, timeout_seconds=1.0
    )
    return ModelRouter(
        providers={"gemini": first, "gemini_2": second},
        routes={
            LLMTask.CHAT_RESPONSE: [
                route("gemini", "primary", 1),
                route("gemini_2", "primary", 2),
                route("gemini", "fallback", 3),
            ]
        },
        circuit_breaker=CircuitBreaker(failure_threshold=1, cooldown_seconds=120, shared_across_tasks=True),
        total_timeout_seconds=1.0,
        on_call=heard.append,
        **kwargs,
    )


def ask(router: ModelRouter):
    return router.generate_structured(
        task=LLMTask.CHAT_RESPONSE, contents="Hi", system_instruction="Reply", response_schema=Answer
    )


def test_an_answer_from_the_first_route_is_counted_as_such():
    heard: list[ModelCallSummary] = []
    router = two_key_router(Provider({"primary": [Answer(answer="hi")]}), Provider({}), heard)

    asyncio.run(ask(router))

    (summary,) = heard
    assert summary.task == "chat_response"
    assert (summary.outcome, summary.provider, summary.model) == ("ok", "gemini", "primary")
    assert (summary.first_route, summary.key_switch, summary.model_switch) == (True, False, False)
    assert (summary.attempts, summary.error_code) == (1, None)


def test_a_quota_error_counts_as_a_key_switch():
    heard: list[ModelCallSummary] = []
    router = two_key_router(
        Provider({"primary": [RetryableLLMError("quota", status_code=429)]}),
        Provider({"primary": [Answer(answer="hi")]}),
        heard,
    )

    asyncio.run(ask(router))

    (summary,) = heard
    assert (summary.provider, summary.model) == ("gemini_2", "primary")
    assert (summary.first_route, summary.key_switch, summary.model_switch) == (False, True, False)
    assert (summary.attempts, summary.error_code) == (2, 429)


def test_an_overload_counts_as_a_model_switch():
    heard: list[ModelCallSummary] = []
    router = two_key_router(
        Provider({"primary": [RetryableLLMError("busy", status_code=503)], "fallback": [Answer(answer="hi")]}),
        Provider({}),
        heard,
    )

    asyncio.run(ask(router))

    (summary,) = heard
    assert summary.model == "fallback"
    assert (summary.key_switch, summary.model_switch, summary.error_code) == (False, True, 503)


def test_requests_that_were_not_answered_are_counted_by_how_they_ended():
    heard: list[ModelCallSummary] = []
    rejected = two_key_router(Provider({"primary": [NonRetryableLLMError("no", status_code=401)]}), Provider({}), heard)
    with pytest.raises(NonRetryableLLMError):
        asyncio.run(ask(rejected))
    busy = RetryableLLMError("busy", status_code=503)
    failed = two_key_router(Provider({"primary": [busy], "fallback": [busy]}), Provider({}), heard)
    with pytest.raises(AllModelsUnavailableError):
        asyncio.run(ask(failed))

    assert [(s.outcome, s.first_route, s.error_code) for s in heard] == [("rejected", False, 401), ("failed", False, 503)]


def test_a_failing_recorder_never_breaks_the_reply():
    def broken(_summary):
        raise RuntimeError("database down")

    router = two_key_router(Provider({"primary": [Answer(answer="hi")]}), Provider({}), [])
    router.on_call = broken

    assert asyncio.run(ask(router)).value.answer == "hi"


def summary(**overrides) -> ModelCallSummary:
    values = dict(
        task="chat_response", outcome="ok", provider="gemini_2", model="primary", first_route=False,
        key_switch=True, model_switch=False, attempts=2, error_code=429, latency_ms=850,
    )
    return ModelCallSummary(**{**values, **overrides})


def test_a_call_is_saved_in_the_background_and_can_be_turned_off(monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(database_session, "async_session_factory", sessions)

        monkeypatch.setenv("MODEL_CALL_LOG", "on")
        usage.record_model_call(summary())
        monkeypatch.setenv("MODEL_CALL_LOG", "off")
        usage.record_model_call(summary(task="safety_classification"))
        await asyncio.gather(*usage._pending)
        async with sessions() as session:
            rows = (await session.execute(select(ModelCall))).scalars().all()
        await engine.dispose()
        return rows

    (row,) = asyncio.run(run())
    assert (row.task, row.provider, row.key_switch, row.error_code, row.latency_ms) == (
        "chat_response", "gemini_2", True, 429, 850,
    )


def call(task: str, outcome: str = "ok", latency: int = 500, **flags) -> CallRecord:
    values = dict(first_route=True, key_switch=False, model_switch=False, error_code=None)
    values.update(flags)
    return CallRecord(
        task, outcome, "gemini", "primary", values["first_route"], values["key_switch"],
        values["model_switch"], values["error_code"], latency, datetime(2026, 11, 6, 9, tzinfo=UTC),
    )


def test_the_report_counts_fallbacks_and_speed_by_task():
    records = [
        call("chat_response", latency=400),
        call("chat_response", latency=600),
        call("chat_response", latency=2000, first_route=False, key_switch=True, error_code=429),
        call("chat_response", outcome="failed", latency=8000, first_route=False, error_code=503),
        call("safety_classification", latency=300),
    ]

    report = summarize(records)

    chat = report["by_task"]["chat_response"]
    assert (chat["calls"], chat["answered"], chat["failed"]) == (4, 3, 1)
    assert chat["first_route_rate"] == round(2 / 3, 4)
    assert chat["key_switch"] == 1
    # Answered ones only: the failed 8 s wait is not a reply time.
    assert (chat["median_ms"], chat["p95_ms"]) == (600, 2000)
    assert chat["first_errors"] == {"429": 1, "503": 1}
    text = format_report(report)
    assert "chat_response" in text and "First errors seen: 429: 1, 503: 1." in text


def test_the_model_report_says_when_there_is_nothing_yet():
    assert format_report(summarize([])) == "No model calls recorded yet."
