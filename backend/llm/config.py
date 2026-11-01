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


def load_model_routes(
    *,
    default_model: str,
) -> dict[LLMTask, list[ModelRoute]]:
    """Load task-specific routes, defaulting to the existing Gemini model."""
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
        # "Remind me to ..." waits for this before the reply.
        LLMTask.REMINDER_EXTRACTION: 8.0,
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
        if len(model_names) > 3:
            raise ValueError(
                f"No more than three models may be configured for {task.value}."
            )
        routes[task] = [
            ModelRoute(
                model=model,
                priority=priority,
                timeout_seconds=task_timeouts[task],
                capabilities=capabilities,
            )
            for priority, model in enumerate(model_names, start=1)
        ]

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
        if len(task_routes) > 3:
            raise ValueError(
                f"No more than three routes may be configured for {task.value}."
            )
        routes[task] = [
            ModelRoute.model_validate(route)
            for route in task_routes
        ]

    return routes
