import asyncio
import logging

from sqlalchemy.exc import SQLAlchemyError

from ..database.session import async_session_factory
from .repository import dispatch_once

logger = logging.getLogger(__name__)

TICK_SECONDS = 60


async def run_reminder_dispatch() -> None:
    """Fire due reminders every minute (started in main.lifespan).

    Firing records a delivery; the browser picks it up from
    GET /users/me/reminders/due. Safe to run in several workers at once:
    each reminder is claimed with a conditional UPDATE (repository.py).
    """
    while True:
        try:
            async with async_session_factory() as session:
                async with session.begin():
                    count = await dispatch_once(session)
            if count:
                # Counts only: never log reminder titles.
                logger.info("Fired %d reminder(s).", count)
        except SQLAlchemyError:
            logger.exception("Reminder dispatch failed.")
        await asyncio.sleep(TICK_SECONDS)
