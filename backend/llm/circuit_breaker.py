import asyncio
import time
from dataclasses import dataclass


@dataclass
class CircuitState:
    consecutive_failures: int = 0
    open_until: float = 0.0


class CircuitBreaker:
    def __init__(
        self,
        *,
        failure_threshold: int = 2,
        cooldown_seconds: float = 30.0,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be positive.")
        if cooldown_seconds <= 0:
            raise ValueError("cooldown_seconds must be positive.")
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._states: dict[tuple[str, str], CircuitState] = {}
        self._lock = asyncio.Lock()

    async def is_available(self, *, provider: str, model: str) -> bool:
        async with self._lock:
            state = self._states.get((provider, model))
            if state is None:
                return True
            if state.open_until == 0.0:
                return True
            if state.open_until <= time.monotonic():
                state.open_until = 0.0
                state.consecutive_failures = 0
                return True
            return False

    async def record_success(self, *, provider: str, model: str) -> None:
        async with self._lock:
            self._states[(provider, model)] = CircuitState()

    async def record_failure(
        self,
        *,
        provider: str,
        model: str,
        cooldown_override: float | None = None,
    ) -> None:
        async with self._lock:
            state = self._states.setdefault(
                (provider, model),
                CircuitState(),
            )
            state.consecutive_failures += 1
            if state.consecutive_failures >= self.failure_threshold:
                cooldown = (
                    cooldown_override
                    if cooldown_override is not None
                    else self.cooldown_seconds
                )
                state.open_until = time.monotonic() + max(0.0, cooldown)
