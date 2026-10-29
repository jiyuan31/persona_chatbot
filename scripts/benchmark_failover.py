"""Replay measured model behaviour through the real router, 100x faster.

    python -m scripts.benchmark_failover

Each turn: turn analysis and safety check in parallel, then the reply;
memory extraction runs in the background. Model behaviour comes from two
probes of the live models on 2026-10-28 (see SCENARIOS). Reports reply
time, how often the analysis/safety fell back to "unavailable", and calls
per model, especially gemini-3.6-flash (limited quota).
"""

import asyncio
import logging
import os
import random
import statistics
import sys
from collections import Counter

sys.path.insert(0, ".")
from dotenv import load_dotenv  # noqa: E402

load_dotenv(".env")

from backend.llm import config  # noqa: E402
from backend.llm.circuit_breaker import CircuitBreaker  # noqa: E402
from backend.llm.models import LLMTask  # noqa: E402
from backend.llm.provider import RetryableLLMError  # noqa: E402
from backend.llm.router import AllModelsUnavailableError, ModelRouter  # noqa: E402

SCALE = 0.01  # 1 real second = 10 ms here
STALL = 10_000.0  # never answers
THINK_SECONDS = 15.0  # the user reads and types between turns
TURNS = 40
SEEDS = range(5)
# Writing a whole reply or analysis takes longer than the one-word probes.
EXTRA_SECONDS = {LLMTask.CHAT_RESPONSE: 3.0, LLMTask.GMMAR_ANALYSIS: 1.0}

# model -> list of (weight, outcome, seconds); outcome "ok" | "503" | "stall"
SCENARIOS = {
    "first probe (lite models overloaded)": {
        "gemini-3.5-flash-lite": [(2, "stall", 0), (1, "ok", 25.0)],
        "gemini-3.1-flash-lite": [(2, "503", 1.0), (1, "ok", 13.6)],
        "gemini-3.8-flash": [(2, "503", 3.0), (1, "stall", 0)],
        "gemini-3.6-flash": [(1, "ok", 1.5)],
        "gemma-4-26b-a4b-it": [(1, "ok", 2.0), (1, "ok", 7.0)],
    },
    "second probe (3.5-lite recovered, gemma down)": {
        "gemini-3.5-flash-lite": [(1, "ok", 6.0)],
        "gemini-3.1-flash-lite": [(2, "503", 1.0), (1, "ok", 6.3)],
        "gemini-3.8-flash": [(2, "503", 1.5), (1, "stall", 0)],
        "gemini-3.6-flash": [(1, "ok", 2.0)],
        "gemma-4-26b-a4b-it": [(1, "stall", 0)],
    },
}


class ReplayProvider:
    def __init__(self, behaviour, rng):
        self.behaviour, self.rng = behaviour, rng
        self.calls = Counter()
        self.task = None

    async def _answer(self, model, task):
        self.calls[model] += 1
        weights, outcomes = zip(*[(w, (o, s)) for w, o, s in self.behaviour[model]])
        outcome, seconds = self.rng.choices(outcomes, weights=weights)[0]
        if outcome == "503":
            await asyncio.sleep(seconds * SCALE)
            raise RetryableLLMError("overloaded", status_code=503)
        if outcome == "stall":
            await asyncio.sleep(STALL)
        await asyncio.sleep((seconds + EXTRA_SECONDS.get(task, 0.0)) * SCALE)

    async def generate_structured(self, *, model, response_schema, **_kwargs):
        await self._answer(model, _kwargs.get("_task"))
        return None

    async def generate_text(self, *, model, **_kwargs):
        await self._answer(model, None)
        return "ok"


def scaled_routes():
    routes = config.load_model_routes(default_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    for task_routes in routes.values():
        for route in task_routes:
            route.timeout_seconds *= SCALE
    return routes


def breaker():
    return CircuitBreaker(
        failure_threshold=getattr(config, "CIRCUIT_FAILURE_THRESHOLD", 2),
        cooldown_seconds=getattr(config, "CIRCUIT_COOLDOWN_SECONDS", 30.0) * SCALE,
    )


async def run(behaviour, seed):
    rng = random.Random(seed)
    provider = ReplayProvider(behaviour, rng)
    router = ModelRouter(
        providers={"gemini": provider},
        routes=scaled_routes(),
        circuit_breaker=breaker(),
        total_timeout_seconds=55.0 * SCALE,
        task_time_budgets={t: b * SCALE for t, b in config.TASK_TIME_BUDGETS.items()},
    )

    async def call(task):
        start = asyncio.get_running_loop().time()
        try:
            # Same path as generate_structured; the task is passed to the
            # replay so it can add that task's extra time.
            await router._route_request(
                task=task,
                required_capabilities={"text", "structured_output"},
                call=lambda _provider, route: router._call_route(
                    route=route,
                    call=lambda *_started: provider.generate_structured(model=route.model, response_schema=None, _task=task),
                ),
            )
            ok = True
        except AllModelsUnavailableError:
            ok = False
        return ok, (asyncio.get_running_loop().time() - start) / SCALE

    times, analysis_down, safety_down, reply_failed = [], 0, 0, 0
    background = []
    for _ in range(TURNS):
        (a_ok, a_s), (s_ok, s_s) = await asyncio.gather(
            call(LLMTask.GMMAR_ANALYSIS), call(LLMTask.SAFETY_CLASSIFICATION)
        )
        r_ok, r_s = await call(LLMTask.CHAT_RESPONSE)
        times.append(max(a_s, s_s) + r_s)
        analysis_down += not a_ok
        safety_down += not s_ok
        reply_failed += not r_ok
        background.append(asyncio.create_task(call(LLMTask.MEMORY_EXTRACTION)))
        await asyncio.sleep(THINK_SECONDS * SCALE)
    for task in background:
        task.cancel()
    return times, analysis_down, safety_down, reply_failed, provider.calls


async def main():
    print(
        f"threshold={getattr(config, 'CIRCUIT_FAILURE_THRESHOLD', 2)} "
        f"cooldown={getattr(config, 'CIRCUIT_COOLDOWN_SECONDS', 30.0)}s "
        f"reply timeout={scaled_routes()[LLMTask.CHAT_RESPONSE][0].timeout_seconds / SCALE:.0f}s "
        f"shared across tasks={getattr(config, 'CIRCUIT_SHARED_ACROSS_TASKS', False)}"
    )
    for name, behaviour in SCENARIOS.items():
        all_times, a_down, s_down, failed, calls = [], 0, 0, 0, Counter()
        for seed in SEEDS:
            t, a, s, f, c = await run(behaviour, seed)
            all_times += t
            a_down, s_down, failed = a_down + a, s_down + s, failed + f
            calls.update(c)
        n = len(all_times)
        all_times.sort()
        print(f"\n{name}  ({n} turns)")
        print(
            f"  reply time: median {statistics.median(all_times):.1f}s  "
            f"90th pct {all_times[int(n * 0.9)]:.1f}s  max {all_times[-1]:.1f}s"
        )
        print(f"  analysis unavailable {a_down / n:.0%}  safety unavailable {s_down / n:.0%}  reply failed {failed / n:.0%}")
        print(f"  gemini-3.6-flash calls per turn {calls['gemini-3.6-flash'] / n:.2f}   all calls: {dict(calls)}")


logging.disable(logging.CRITICAL)
asyncio.run(main())
