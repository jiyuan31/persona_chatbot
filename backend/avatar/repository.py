import asyncio
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import UserAvatar, UserAvatarVersion
from .schemas import AvatarSource


class AvatarRepository:
    """Persist avatar state in PostgreSQL when available, otherwise use the legacy in-memory fallback."""

    def __init__(self) -> None:
        self._avatars_by_user: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    async def get_by_user(
        self,
        user_id: str,
        session: AsyncSession | None = None,
    ) -> dict[str, Any] | None:
        if session is not None:
            try:
                return await self._get_by_user_db(session=session, user_id=user_id)
            except Exception:
                pass

        async with self._lock:
            avatar = self._avatars_by_user.get(user_id)
            if avatar is None:
                return None
            return deepcopy(avatar)

    async def save(
        self,
        *,
        user_id: str,
        source: AvatarSource,
        portrait_asset_id: str | None,
        configuration: dict[str, Any],
        session: AsyncSession | None = None,
        change_source: str = "avatar_selection",
    ) -> dict[str, Any]:
        if session is not None:
            try:
                return await self._save_db(
                    session=session,
                    user_id=user_id,
                    source=source,
                    portrait_asset_id=portrait_asset_id,
                    configuration=configuration,
                    change_source=change_source,
                )
            except Exception:
                pass

        async with self._lock:
            existing = self._avatars_by_user.get(user_id)
            now = datetime.now(UTC)

            if existing is None:
                saved_avatar = {
                    "id": str(uuid4()),
                    "user_id": user_id,
                    "source": source,
                    "portrait_asset_id": portrait_asset_id,
                    "configuration": deepcopy(configuration),
                    "version": 1,
                    "created_at": now,
                    "updated_at": now,
                }
            else:
                saved_avatar = {
                    **existing,
                    "source": source,
                    "portrait_asset_id": portrait_asset_id,
                    "configuration": deepcopy(configuration),
                    "version": existing["version"] + 1,
                    "updated_at": now,
                }

            self._avatars_by_user[user_id] = saved_avatar
            return deepcopy(saved_avatar)

    async def delete_by_user(
        self,
        user_id: str,
    ) -> bool:
        async with self._lock:
            if user_id not in self._avatars_by_user:
                return False
            del self._avatars_by_user[user_id]
            return True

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