"""Saving how each model request went (ModelCall), for backend/llm/report.py.

The router calls ``record_model_call`` after every request; the row is
written in the background, so a reply never waits for it, and a failed
write is only logged. Set MODEL_CALL_LOG=off to stop recording (the tests do).
"""

import asyncio
import logging
import os

from ..database.models import ModelCall
from .router import ModelCallSummary


logger = logging.getLogger(__name__)
# Unfinished writes: the event loop keeps only weak references to tasks.
_pending: set[asyncio.Task[None]] = set()


def recording_enabled() -> bool:
    return os.getenv("MODEL_CALL_LOG", "on").strip().lower() not in {"off", "0", "false", "no"}


async def _save(summary: ModelCallSummary) -> None:
    from ..database.session import async_session_factory

    async with async_session_factory() as session, session.begin():
        session.add(
            ModelCall(
                task=summary.task,
                outcome=summary.outcome,
                provider=summary.provider,
                model=summary.model,
                first_route=summary.first_route,
                key_switch=summary.key_switch,
                model_switch=summary.model_switch,
                attempts=summary.attempts,
                error_code=summary.error_code,
                latency_ms=summary.latency_ms,
            )
        )


def _finished(task: asyncio.Task[None]) -> None:
    _pending.discard(task)
    if not task.cancelled() and task.exception() is not None:
        logger.warning("Could not save a model call: %s", task.exception())


def record_model_call(summary: ModelCallSummary) -> None:
    if not recording_enabled():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    task = loop.create_task(_save(summary))
    _pending.add(task)
    task.add_done_callback(_finished)
