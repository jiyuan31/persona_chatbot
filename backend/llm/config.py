import json
import os
from typing import Any

from .models import LLMTask, ModelRoute


# Overall time limit per request for a task, across all of its models (each
# model still has its own timeout_seconds). The turn analysis has a fallback,
# so a reply should not wait on it trying model after model in an outage.
TASK_TIME_BUDGETS: dict[LLMTask, float] = {
    LLMTask.GMMAR_ANALYSIS: 8.0,
}

# Model health changes by the minute (an overloaded model answers 503 or
# stalls). One overload or timeout skips that model for two minutes, for
# every task, so the next turns go straight to a model that answers.
CIRCUIT_FAILURE_THRESHOLD = 1
CIRCUIT_COOLDOWN_SECONDS = 120.0
CIRCUIT_SHARED_ACROSS_TASKS = True

# A streamed reply has its route's timeout to start; once text is flowing it
# is not stuck, and may run this long in all.
STREAMING_TIMEOUT_SECONDS = 35.0


# A task takes at most this many models; each is tried on every API key.
MAXIMUM_MODELS_PER_TASK = 3


def load_gemini_api_keys() -> list[str]:
    """GEMINI_API_KEY first, then the comma-separated GEMINI_API_KEYS
    (duplicates and blanks dropped)."""
    keys = [os.getenv("GEMINI_API_KEY", "")]
    keys.extend(os.getenv("GEMINI_API_KEYS", "").split(","))
    return list(dict.fromkeys(key.strip() for key in keys if key.strip()))


def gemini_provider_name(index: int) -> str:
    """The first key keeps the name "gemini", so routes that name it still
    work; the others are "gemini_2", "gemini_3", ..."""
    return "gemini" if index == 0 else f"gemini_{index + 1}"


def _across_providers(
    routes: list[ModelRoute],
    providers: list[str],
) -> list[ModelRoute]:
    """Each route once per provider, model by model: a 429 on one key moves
    to the same model on the next key before the next model is tried."""
    expanded = [
        route.model_copy(update={"provider": provider}, deep=True)
        for route in sorted(routes, key=lambda route: route.priority)
        for provider in providers
    ]
    for priority, route in enumerate(expanded, start=1):
        route.priority = priority
    return expanded


def load_model_routes(
    *,
    default_model: str,
    providers: list[str] | None = None,
) -> dict[LLMTask, list[ModelRoute]]:
    """Load task-specific routes, defaulting to the existing Gemini model.

    ``providers`` are the registered Gemini providers, one per API key. A
    route that does not name its provider is repeated for each of them."""
    providers = providers or [gemini_provider_name(0)]
    routes: dict[LLMTask, list[ModelRoute]] = {}
    task_timeouts = {
        LLMTask.SAFETY_CLASSIFICATION: 6.0,
        LLMTask.GMMAR_ANALYSIS: 10.0,
        # To start a streamed reply (see STREAMING_TIMEOUT_SECONDS), or to
        # finish one that is not streamed.
        LLMTask.CHAT_RESPONSE: 15.0,
        LLMTask.MEMORY_EXTRACTION: 10.0,
        LLMTask.SUMMARIZATION: 40.0,
        LLMTask.ACTIVITY_SELECTION: 10.0,
        LLMTask.AUDIO_TRANSCRIPTION: 45.0,
        # "Remind me to ..." waits for this before the reply (main.py,
        # REMINDER_WAIT_SECONDS). Short, so a backup model still fits: one
        # 503 took 7.5 s of an 8 s wait, and no card was offered.
        LLMTask.REMINDER_EXTRACTION: 5.0,
    }

    for task in LLMTask:
        capabilities = (
            {"text", "audio"}
            if task == LLMTask.AUDIO_TRANSCRIPTION
            else {"text", "structured_output"}
        )
        task_models = os.getenv(
            f"LLM_{task.name}_MODELS",
            default_model,
        )
        model_names = [
            model.strip()
            for model in task_models.split(",")
            if model.strip()
        ]
        if not model_names:
            raise ValueError(
                f"At least one model must be configured for {task.value}."
            )
        if len(model_names) > MAXIMUM_MODELS_PER_TASK:
            raise ValueError(
                f"No more than three models may be configured for {task.value}."
            )
        routes[task] = _across_providers(
            [
                ModelRoute(
                    model=model,
                    priority=priority,
                    timeout_seconds=task_timeouts[task],
                    capabilities=capabilities,
                )
                for priority, model in enumerate(model_names, start=1)
            ],
            providers,
        )

    configured_routes = os.getenv("LLM_ROUTES_JSON")
    if not configured_routes:
        return routes

    parsed: Any = json.loads(configured_routes)
    if not isinstance(parsed, dict):
        raise ValueError("LLM_ROUTES_JSON must be a JSON object.")

    for task_name, task_routes in parsed.items():
        task = LLMTask(task_name)
        if not isinstance(task_routes, list) or not task_routes:
            raise ValueError(
                f"Routes for {task.value} must be a non-empty list."
            )
        expand = all(
            isinstance(route, dict) and "provider" not in route
            for route in task_routes
        )
        # Three models, or three per key when the routes name their keys.
        limit = MAXIMUM_MODELS_PER_TASK * (1 if expand else len(providers))
        if len(task_routes) > limit:
            raise ValueError(
                f"No more than {limit} routes may be configured for {task.value}."
            )
        if expand:
            routes[task] = _across_providers(
                [ModelRoute.model_validate(route) for route in task_routes],
                providers,
            )
        else:
            # Routes that name their providers are used as written.
            routes[task] = [
                ModelRoute.model_validate(route)
                for route in task_routes
            ]

    return routes
