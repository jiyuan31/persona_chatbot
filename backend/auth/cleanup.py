import asyncio
import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, exists, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import AuthSession, LoginFlow, User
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
    await session.execute(
        delete(User).where(
            User.account_type == "guest",
            User.updated_at < retention_cutoff,
            has_auth_session,
            ~has_live_auth_session,
        )
    )
    await session.execute(
        delete(LoginFlow).where(
            LoginFlow.expires_at < now - timedelta(days=1)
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


async def run_auth_cleanup_daily(
    profile_repository: Any | None = None,
) -> None:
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
            if profile_repository is not None:
                await profile_repository.delete_expired_profiles(
                    retention_days
                )
        except SQLAlchemyError:
            logger.exception("Daily expired-auth cleanup failed.")
