import asyncio
import logging
import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import AppFeedback, AuthSession, LoginFlow, ModelCall, User
from ..database.session import async_session_factory


logger = logging.getLogger(__name__)


def guest_data_retention_days() -> int:
    try:
        days = int(os.getenv("GUEST_DATA_RETENTION_DAYS", "30"))
    except ValueError as exc:
        raise RuntimeError(
            "GUEST_DATA_RETENTION_DAYS must be a positive number of days."
        ) from exc
    if days < 1 or days > 3650:
        raise RuntimeError(
            "GUEST_DATA_RETENTION_DAYS must be between 1 and 3650."
        )
    return days


def model_call_retention_days() -> int:
    """How long model call counts are kept: MODEL_CALL_RETENTION_DAYS, 90 by default."""
    try:
        days = int(os.getenv("MODEL_CALL_RETENTION_DAYS", "90"))
    except ValueError:
        return 90
    return min(max(days, 1), 3650)


async def clean_expired_auth_data(
    session: AsyncSession,
    retention_days: int | None = None,
) -> None:
    now = datetime.now(UTC)
    retention_days = retention_days or guest_data_retention_days()
    retention_cutoff = now - timedelta(days=retention_days)
    has_auth_session = exists().where(AuthSession.user_id == User.id)
    has_live_auth_session = exists().where(
        AuthSession.user_id == User.id,
        AuthSession.revoked_at.is_(None),
        AuthSession.expires_at > now,
    )
    expired_guest = (
        User.account_type == "guest",
        User.updated_at < retention_cutoff,
        has_auth_session,
        ~has_live_auth_session,
    )
    # Problems and suggestions they sent are kept, without who sent them
    # (done here too: SQLite applies ON DELETE SET NULL only with foreign keys on).
    await session.execute(
        update(AppFeedback)
        .where(AppFeedback.user_id.in_(select(User.id).where(*expired_guest)))
        .values(user_id=None)
    )
    await session.execute(delete(User).where(*expired_guest))
    await session.execute(
        delete(LoginFlow).where(
            LoginFlow.expires_at < now - timedelta(days=1)
        )
    )
    # Model call counts (backend/llm/report.py) are kept for a while only.
    await session.execute(
        delete(ModelCall).where(
            ModelCall.created_at < now - timedelta(days=model_call_retention_days())
        )
    )
    await session.execute(
        delete(AuthSession).where(
            or_(
                AuthSession.expires_at < now,
                AuthSession.revoked_at.is_not(None),
            )
        )
    )


async def run_auth_cleanup_daily() -> None:
    try:
        retention_days = guest_data_retention_days()
    except RuntimeError as exc:
        logger.error("Daily expired-auth cleanup is disabled: %s", exc)
        return
    while True:
        await asyncio.sleep(24 * 60 * 60)
        try:
            async with async_session_factory() as session:
                async with session.begin():
                    await clean_expired_auth_data(session, retention_days)
        # Any error: log it and try again tomorrow. Nothing awaits this
        # task, so an error let through would end the daily cleanup silently.
        except Exception:
            logger.exception("Daily expired-auth cleanup failed.")
