import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel

from .circuit_breaker import CircuitBreaker
from .config import STREAMING_TIMEOUT_SECONDS
from .models import (
    FailureType,
    LLMTask,
    ModelRoute,
    RoutedResult,
    RoutingAttempt,
)
from .provider import (
    InvalidModelOutputError,
    LLMProvider,
    ModelContents,
    NonRetryableLLMError,
    RetryableLLMError,
    TextCallback,
)


logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)
R = TypeVar("R")
RouteCall = Callable[[LLMProvider, ModelRoute], Awaitable[R]]
# How long a model that answered 404 is skipped (for the task that hit it).
MISSING_MODEL_COOLDOWN_SECONDS = 600.0
# A key's own quota or rate limit: the same model may still answer on another
# API key. Any other retryable failure (overload, timeout) is the model's.
KEY_LIMIT_STATUS_CODES = {429}


@dataclass(frozen=True)
class ModelCallSummary:
    """How one routed request went, for counting (backend/llm/usage.py).

    ``first_route``: answered by the task's first route. ``key_switch``: the
    first route's model, on another API key. ``model_switch``: another model.
    """

    task: str
    # "ok", "failed" (no model answered in time), "rejected" (a request the
    # provider refused), "invalid_output" or "cancelled".
    outcome: str
    provider: str | None
    model: str | None
    first_route: bool
    key_switch: bool
    model_switch: bool
    attempts: int
    error_code: int | None
    latency_ms: int


class AllModelsUnavailableError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        task: LLMTask,
        attempts: list[RoutingAttempt],
    ) -> None:
        self.task = task
        self.attempts = attempts
        super().__init__(message)


class ModelRouter:
    def __init__(
        self,
        *,
        providers: dict[str, LLMProvider],
        routes: dict[LLMTask, list[ModelRoute]],
        circuit_breaker: CircuitBreaker,
        total_timeout_seconds: float = 55.0,
        task_time_budgets: dict[LLMTask, float] | None = None,
        on_call: Callable[[ModelCallSummary], None] | None = None,
    ) -> None:
        """``on_call`` hears how each request went (it must not block)."""
        if total_timeout_seconds <= 0:
            raise ValueError("total_timeout_seconds must be positive.")
        if any(budget <= 0 for budget in (task_time_budgets or {}).values()):
            raise ValueError("Task time budgets must be positive.")
        self.providers = providers
        self.routes = {
            task: sorted(task_routes, key=lambda route: route.priority)
            for task, task_routes in routes.items()
        }
        self.circuit_breaker = circuit_breaker
        self.total_timeout_seconds = total_timeout_seconds
        self.task_time_budgets = dict(task_time_budgets or {})
        self.on_call = on_call

        concurrency: dict[tuple[str, str], int] = {}
        for task_routes in self.routes.values():
            for route in task_routes:
                if route.provider not in self.providers:
                    raise ValueError(
                        f"No provider is registered for {route.provider!r}."
                    )
                key = (route.provider, route.model)
                current = concurrency.get(key, route.maximum_concurrency)
                concurrency[key] = min(current, route.maximum_concurrency)
        self._semaphores = {
            key: asyncio.Semaphore(limit)
            for key, limit in concurrency.items()
        }

    async def generate_structured(
        self,
        *,
        task: LLMTask,
        contents: ModelContents,
        system_instruction: str,
        response_schema: type[T],
        temperature: float = 0.3,
        required_capabilities: set[str] | None = None,
        on_text: TextCallback | None = None,
        bypass_circuit: bool = False,
    ) -> RoutedResult[T]:
        """``on_text`` streams the reply. A route that fails part-way is
        retried from the start, so the text passed to it can start over.

        ``bypass_circuit`` tries every route even if its circuit is open: for
        a request that must not be skipped (a safety check's retry)."""
        async def call(provider: LLMProvider, route: ModelRoute) -> T:
            async def request(text_started: Callable[[], None]) -> T:
                streaming: dict[str, TextCallback] = {}
                if on_text is not None:
                    async def forward(text: str) -> None:
                        text_started()
                        await on_text(text)

                    streaming["on_text"] = forward
                return await provider.generate_structured(
                    model=route.model,
                    contents=contents,
                    system_instruction=system_instruction,
                    response_schema=response_schema,
                    temperature=temperature,
                    **streaming,
                )

            return await self._call_route(route=route, call=request)

        return await self._route_request(
            task=task,
            required_capabilities=(
                required_capabilities
                or {"text", "structured_output"}
            ),
            call=call,
            bypass_circuit=bypass_circuit,
        )

    async def generate_text(
        self,
        *,
        task: LLMTask,
        contents: ModelContents,
        temperature: float = 0.0,
        required_capabilities: set[str] | None = None,
    ) -> RoutedResult[str]:
        async def call(provider: LLMProvider, route: ModelRoute) -> str:
            return await self._call_route(
                route=route,
                call=lambda _text_started: provider.generate_text(
                    model=route.model,
                    contents=contents,
                    temperature=temperature,
                ),
            )

        return await self._route_request(
            task=task,
            required_capabilities=(
                required_capabilities or {"text"}
            ),
            call=call,
        )

    async def _route_request(
        self,
        *,
        task: LLMTask,
        required_capabilities: set[str],
        call: RouteCall[R],
        bypass_circuit: bool = False,
    ) -> RoutedResult[R]:
        task_routes = [
            route
            for route in self.routes.get(task, [])
            if (
                route.enabled
                and required_capabilities.issubset(route.capabilities)
            )
        ]
        if not task_routes:
            raise AllModelsUnavailableError(
                f"No compatible model route is configured for {task.value}.",
                task=task,
                attempts=[],
            )

        attempts: list[RoutingAttempt] = []
        started_at = time.monotonic()
        outcome = "failed"
        try:
            result = await self._try_routes(
                task=task,
                task_routes=task_routes,
                call=call,
                bypass_circuit=bypass_circuit,
                attempts=attempts,
            )
            outcome = "ok"
            return result
        except NonRetryableLLMError:
            outcome = "rejected"
            raise
        except InvalidModelOutputError:
            outcome = "invalid_output"
            raise
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        finally:
            self._report(
                task=task,
                outcome=outcome,
                primary_route=task_routes[0],
                attempts=attempts,
                latency_ms=int((time.monotonic() - started_at) * 1000),
            )

    def _report(
        self,
        *,
        task: LLMTask,
        outcome: str,
        primary_route: ModelRoute,
        attempts: list[RoutingAttempt],
        latency_ms: int,
    ) -> None:
        if self.on_call is None:
            return
        served = attempts[-1] if attempts and outcome == "ok" else None
        last = attempts[-1] if attempts else None
        summary = ModelCallSummary(
            task=task.value,
            outcome=outcome,
            provider=last.provider if last else None,
            model=last.model if last else None,
            first_route=bool(
                served
                and served.provider == primary_route.provider
                and served.model == primary_route.model
            ),
            key_switch=bool(
                served
                and served.model == primary_route.model
                and served.provider != primary_route.provider
            ),
            model_switch=bool(served and served.model != primary_route.model),
            attempts=len(attempts),
            error_code=next(
                (attempt.error_code for attempt in attempts if not attempt.succeeded),
                None,
            ),
            latency_ms=latency_ms,
        )
        try:
            self.on_call(summary)
        except Exception:
            # Counting must never break a reply.
            logger.exception("Could not record a model call.")

    async def _try_routes(
        self,
        *,
        task: LLMTask,
        task_routes: list[ModelRoute],
        call: RouteCall[R],
        bypass_circuit: bool,
        attempts: list[RoutingAttempt],
    ) -> RoutedResult[R]:
        """The routes in order; every attempt is added to ``attempts``."""
        time_limit = min(
            self.total_timeout_seconds,
            self.task_time_budgets.get(task, self.total_timeout_seconds),
        )
        try:
            async with asyncio.timeout(time_limit):
                for route in task_routes:
                    if not bypass_circuit and not await self.circuit_breaker.is_available(
                        provider=route.provider,
                        model=route.model,
                        task=task.value,
                    ):
                        logger.info(
                            "Skipping model with open circuit: task=%s provider=%s model=%s",
                            task.value,
                            route.provider,
                            route.model,
                        )
                        continue

                    provider = self.providers[route.provider]
                    for attempt_number in range(route.maximum_attempts):
                        started_at = time.monotonic()
                        try:
                            value = await call(provider, route)
                        except RetryableLLMError as exc:
                            latency_ms = int(
                                (time.monotonic() - started_at) * 1000
                            )
                            attempts.append(
                                RoutingAttempt(
                                    provider=route.provider,
                                    model=route.model,
                                    succeeded=False,
                                    latency_ms=latency_ms,
                                    failure_type=FailureType.RETRYABLE,
                                    error_code=exc.status_code,
                                )
                            )
                            await self.circuit_breaker.record_failure(
                                provider=route.provider,
                                model=route.model,
                                cooldown_override=exc.retry_after_seconds,
                                task=task.value,
                                whole_model=(
                                    exc.status_code not in KEY_LIMIT_STATUS_CODES
                                ),
                            )
                            logger.warning(
                                "Retryable model failure: task=%s provider=%s model=%s status=%s latency_ms=%d",
                                task.value,
                                route.provider,
                                route.model,
                                exc.status_code,
                                latency_ms,
                            )
                            if attempt_number + 1 < route.maximum_attempts:
                                retry_after = exc.retry_after_seconds
                                if retry_after is not None and retry_after > 3.0:
                                    break
                                delay = min(
                                    retry_after
                                    if retry_after is not None
                                    else 2**attempt_number,
                                    3.0,
                                )
                                await asyncio.sleep(delay)
                            continue
                        except InvalidModelOutputError:
                            latency_ms = int(
                                (time.monotonic() - started_at) * 1000
                            )
                            attempts.append(
                                RoutingAttempt(
                                    provider=route.provider,
                                    model=route.model,
                                    succeeded=False,
                                    latency_ms=latency_ms,
                                    failure_type=FailureType.INVALID_OUTPUT,
                                )
                            )
                            logger.warning(
                                "Invalid structured output: task=%s provider=%s model=%s latency_ms=%d",
                                task.value,
                                route.provider,
                                route.model,
                                latency_ms,
                            )
                            raise
                        except NonRetryableLLMError as exc:
                            attempts.append(
                                RoutingAttempt(
                                    provider=route.provider,
                                    model=route.model,
                                    succeeded=False,
                                    latency_ms=int(
                                        (time.monotonic() - started_at) * 1000
                                    ),
                                    failure_type=FailureType.NON_RETRYABLE,
                                    error_code=exc.status_code,
                                )
                            )
                            if exc.status_code == 404:
                                # This model is not available to this account
                                # (retired or unknown): another model may be,
                                # and this one is not tried again for a while.
                                await self.circuit_breaker.open(
                                    provider=route.provider,
                                    model=route.model,
                                    seconds=MISSING_MODEL_COOLDOWN_SECONDS,
                                    task=task.value,
                                )
                                logger.error(
                                    "Model not available, trying the next one: task=%s provider=%s model=%s",
                                    task.value,
                                    route.provider,
                                    route.model,
                                )
                                break
                            logger.error(
                                "Non-retryable model failure: task=%s provider=%s model=%s status=%s",
                                task.value,
                                route.provider,
                                route.model,
                                exc.status_code,
                            )
                            raise
                        else:
                            attempts.append(
                                RoutingAttempt(
                                    provider=route.provider,
                                    model=route.model,
                                    succeeded=True,
                                    latency_ms=int(
                                        (time.monotonic() - started_at) * 1000
                                    ),
                                )
                            )
                            await self.circuit_breaker.record_success(
                                provider=route.provider,
                                model=route.model,
                                task=task.value,
                            )
                            logger.info(
                                "Model request succeeded: task=%s provider=%s model=%s attempts=%d fallback=%s latencies_ms=%s",
                                task.value,
                                route.provider,
                                route.model,
                                len(attempts),
                                len(attempts) > 1,
                                [attempt.latency_ms for attempt in attempts],
                            )
                            return RoutedResult[R](
                                value=value,
                                provider=route.provider,
                                model=route.model,
                                attempts=attempts,
                            )
        except TimeoutError as exc:
            logger.warning(
                "Model routing time limit reached: task=%s limit_seconds=%.1f latencies_ms=%s",
                task.value,
                time_limit,
                [attempt.latency_ms for attempt in attempts],
            )
            raise AllModelsUnavailableError(
                "The total model routing timeout was exceeded.",
                task=task,
                attempts=attempts,
            ) from exc

        raise AllModelsUnavailableError(
            "All compatible models are currently unavailable.",
            task=task,
            attempts=attempts,
        )

    async def _call_route(
        self,
        *,
        route: ModelRoute,
        call: Callable[[Callable[[], None]], Awaitable[R]],
    ) -> R:
        """``call`` gets a function to call when streamed text arrives: a
        model has ``route.timeout_seconds`` to start, and once text is
        flowing it may run to STREAMING_TIMEOUT_SECONDS in all."""
        try:
            async with self._semaphores[(route.provider, route.model)]:
                started_at = asyncio.get_running_loop().time()
                async with asyncio.timeout(route.timeout_seconds) as limit:
                    def text_started() -> None:
                        limit.reschedule(
                            started_at + max(route.timeout_seconds, STREAMING_TIMEOUT_SECONDS)
                        )

                    return await call(text_started)
        except TimeoutError as exc:
            raise RetryableLLMError(
                "The model request timed out.",
                status_code=504,
            ) from exc
