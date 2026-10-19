import json
import os
from typing import Any

from .models import LLMTask, ModelRoute


def load_model_routes(
    *,
    default_model: str,
) -> dict[LLMTask, list[ModelRoute]]:
    """Load task-specific routes, defaulting to the existing Gemini model."""
    routes: dict[LLMTask, list[ModelRoute]] = {}
    task_timeouts = {
        LLMTask.SAFETY_CLASSIFICATION: 6.0,
        LLMTask.GMMAR_ANALYSIS: 10.0,
        LLMTask.CHAT_RESPONSE: 35.0,
        LLMTask.MEMORY_EXTRACTION: 10.0,
        LLMTask.SUMMARIZATION: 40.0,
        LLMTask.ACTIVITY_SELECTION: 10.0,
        LLMTask.AUDIO_TRANSCRIPTION: 45.0,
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
