import asyncio
import logging
from datetime import UTC, datetime
from typing import Callable

from sqlalchemy.ext.asyncio import AsyncSession

from ..database.session import async_session_factory
from .push import claim_pushes, send_pushes, vapid_config
from .repository import dispatch_once

logger = logging.getLogger(__name__)

TICK_SECONDS = 60


async def dispatch_tick(
    session_factory: Callable[[], AsyncSession] = async_session_factory,
    now: datetime | None = None,
) -> int:
    """Fire due reminders, then push them to subscribed devices (when VAPID
    keys are set). Pushes are claimed in the same transaction as the tick
    and sent only after it is committed."""
    now = now or datetime.now(UTC)
    config = vapid_config()
    async with session_factory() as session:
        async with session.begin():
            count = await dispatch_once(session, now)
            pushes = await claim_pushes(session, now) if config else []
    if pushes:
        sent = await send_pushes(pushes, config, session_factory)
        logger.info("Pushed %d of %d reminder notification(s).", sent, len(pushes))
    return count


async def run_reminder_dispatch() -> None:
    """Fire due reminders every minute (started in main.lifespan).

    Firing records a delivery; the browser picks it up from
    GET /users/me/reminders/due, and a Web Push reaches a subscribed device
    while the app is closed (push.py). Safe to run in several workers at
    once: each reminder is claimed with a conditional UPDATE (repository.py).

    Any error is logged and the next tick runs as usual. Nothing awaits this
    task, so an error let through would end it silently: no reminder would
    fire for anyone until the next restart (this happened in November 2026,
    when the push library rejected VAPID_SUBJECT).
    """
    while True:
        try:
            count = await dispatch_tick()
            if count:
                # Counts only: never log reminder titles.
                logger.info("Fired %d reminder(s).", count)
        except Exception:
            logger.exception("Reminder dispatch failed; trying again in a minute.")
        await asyncio.sleep(TICK_SECONDS)
