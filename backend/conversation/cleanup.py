import asyncio
import logging


from ..database.session import async_session_factory
from ..gmmar.state_repository import conversation_state_repository
from .privacy import private_retention_hours
from .repository import ConversationRepository

logger = logging.getLogger(__name__)

SWEEP_INTERVAL_SECONDS = 60 * 60

repository = ConversationRepository()


async def purge_expired_private_sessions() -> int:
    async with async_session_factory() as session:
        async with session.begin():
            expired = await repository.purge_expired_private(session=session)
    for user_id, conversation_id in expired:
        await conversation_state_repository.forget(
            user_id=user_id, conversation_id=conversation_id
        )
    return len(expired)


async def run_private_session_cleanup() -> None:
    """Delete expired private sessions at startup and then every hour.

    Sessions are hidden from the API the moment they expire; this sweep is
    what removes their rows, so storage lasts at most retention + 1 hour.
    """
    try:
        private_retention_hours()
    except RuntimeError as exc:
        logger.error("Private-session cleanup is disabled: %s", exc)
        return
    while True:
        try:
            count = await purge_expired_private_sessions()
            if count:
                # Counts only: never log conversation ids or content.
                logger.info("Deleted %d expired private session(s).", count)
        # Any error: log it and sweep again next hour. Nothing awaits this
        # task, so an error let through would stop private sessions from
        # being deleted at all.
        except Exception:
            logger.exception("Private-session cleanup failed.")
        await asyncio.sleep(SWEEP_INTERVAL_SECONDS)
