from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import UserAvatar, UserAvatarVersion
from .schemas import AvatarSource


class AvatarRepository:
    """The user's avatar, kept in the database.

    A database error is raised to the caller. It used to be swallowed, with
    the avatar then read from or saved to process memory: a save looked
    successful but was gone after a restart.
    """

    async def get_by_user(
        self,
        user_id: str,
        *,
        session: AsyncSession,
    ) -> dict[str, Any] | None:
        return await self._get_by_user_db(session=session, user_id=user_id)

    async def save(
        self,
        *,
        user_id: str,
        source: AvatarSource,
        portrait_asset_id: str | None,
        configuration: dict[str, Any],
        session: AsyncSession,
        change_source: str = "avatar_selection",
    ) -> dict[str, Any]:
        return await self._save_db(
            session=session,
            user_id=user_id,
            source=source,
            portrait_asset_id=portrait_asset_id,
            configuration=configuration,
            change_source=change_source,
        )

    async def _get_by_user_db(
        self,
        *,
        session: AsyncSession,
        user_id: str,
    ) -> dict[str, Any] | None:
        statement = select(UserAvatar).where(UserAvatar.user_id == user_id)
        result = await session.execute(statement)
        avatar = result.scalar_one_or_none()
        if avatar is None:
            return None
        return self._to_dict(avatar)

    async def _save_db(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        source: str,
        portrait_asset_id: str | None,
        configuration: dict[str, Any],
        change_source: str,
    ) -> dict[str, Any]:
        statement = (
            select(UserAvatar).where(UserAvatar.user_id == user_id).with_for_update()
        )
        result = await session.execute(statement)
        avatar = result.scalar_one_or_none()
        now = datetime.now(UTC)

        if avatar is None:
            avatar = UserAvatar(
                user_id=user_id,
                source=source,
                portrait_asset_id=portrait_asset_id,
                configuration=deepcopy(configuration),
                version=1,
            )
            session.add(avatar)
            await session.flush()
        else:
            avatar.version += 1
            avatar.source = source
            avatar.portrait_asset_id = portrait_asset_id
            avatar.configuration = deepcopy(configuration)
            avatar.updated_at = now
            await session.flush()

        history = UserAvatarVersion(
            avatar_id=avatar.id,
            version=avatar.version,
            source=source,
            portrait_asset_id=portrait_asset_id,
            configuration=deepcopy(configuration),
            change_source=change_source,
            created_at=now,
        )
        session.add(history)
        await session.flush()
        return self._to_dict(avatar)

    @staticmethod
    def _to_dict(avatar: UserAvatar) -> dict[str, Any]:
        return {
            "id": str(avatar.id),
            "user_id": avatar.user_id,
            "source": avatar.source,
            "portrait_asset_id": avatar.portrait_asset_id,
            "configuration": deepcopy(avatar.configuration),
            "version": avatar.version,
            "created_at": avatar.created_at,
            "updated_at": avatar.updated_at,
        }