import asyncio
import time
from dataclasses import dataclass


@dataclass
class CircuitState:
    consecutive_failures: int = 0
    open_until: float = 0.0


# The provider part of the key a whole-model failure is counted under.
ANY_PROVIDER = "*"


class CircuitBreaker:
    """Skips a model after repeated failures.

    By default failures are counted separately for each task. With
    ``shared_across_tasks`` an overload or timeout seen by one task (the
    safety check) also skips that model for the others (the turn analysis,
    the reply), so each does not have to find out on its own. A model that
    is missing (``open``) is still skipped only for the task that hit it.

    A failure recorded for the ``whole_model`` (an overload or timeout, which
    any API key would meet) skips that model on every provider; one that
    belongs to a single key (its quota, 429) skips it only on that key.
    """

    def __init__(
        self,
        *,
        failure_threshold: int = 2,
        cooldown_seconds: float = 30.0,
        shared_across_tasks: bool = False,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be positive.")
        if cooldown_seconds <= 0:
            raise ValueError("cooldown_seconds must be positive.")
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.shared_across_tasks = shared_across_tasks
        self._states: dict[tuple[str | None, str, str], CircuitState] = {}
        self._lock = asyncio.Lock()

    def _failure_key(self, task: str | None, provider: str, model: str) -> tuple[str | None, str, str]:
        return (None if self.shared_across_tasks else task, provider, model)

    def _closed(self, key: tuple[str | None, str, str]) -> bool:
        state = self._states.get(key)
        if state is None or state.open_until == 0.0:
            return True
        if state.open_until <= time.monotonic():
            state.open_until = 0.0
            state.consecutive_failures = 0
            return True
        return False

    async def is_available(self, *, provider: str, model: str, task: str | None = None) -> bool:
        async with self._lock:
            keys = {
                (task, provider, model),
                self._failure_key(task, provider, model),
                self._failure_key(task, ANY_PROVIDER, model),
            }
            return all(self._closed(key) for key in keys)

    async def record_success(self, *, provider: str, model: str, task: str | None = None) -> None:
        async with self._lock:
            self._states[(task, provider, model)] = CircuitState()
            self._states[self._failure_key(task, provider, model)] = CircuitState()
            self._states[self._failure_key(task, ANY_PROVIDER, model)] = CircuitState()

    async def open(
        self,
        *,
        provider: str,
        model: str,
        seconds: float,
        task: str | None = None,
    ) -> None:
        """Skip the model for ``seconds`` right away (e.g. it does not exist)."""
        async with self._lock:
            state = self._states.setdefault((task, provider, model), CircuitState())
            state.open_until = time.monotonic() + max(0.0, seconds)

    async def record_failure(
        self,
        *,
        provider: str,
        model: str,
        cooldown_override: float | None = None,
        task: str | None = None,
        whole_model: bool = False,
    ) -> None:
        async with self._lock:
            state = self._states.setdefault(
                self._failure_key(
                    task,
                    ANY_PROVIDER if whole_model else provider,
                    model,
                ),
                CircuitState(),
            )
            state.consecutive_failures += 1
            if state.consecutive_failures >= self.failure_threshold:
                # At least the usual cooldown; longer if the provider asks
                # ("Retry-After").
                cooldown = max(cooldown_override or 0.0, self.cooldown_seconds)
                state.open_until = time.monotonic() + cooldown
