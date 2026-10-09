"""In-memory repository for persisting the user-selected avatar choice."""

import asyncio
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4


AvatarSource = Literal[
    "none",
    "catalog",
    "generated",
    "uploaded",
]


class AvatarRepository:
    """
    Temporary in-memory avatar repository.

    Data will be lost whenever the FastAPI server restarts.
    Replace this with a PostgreSQL implementation later.
    """

    def __init__(self) -> None:
        self._avatars_by_user: dict[
            str,
            dict[str, Any],
        ] = {}

        self._lock = asyncio.Lock()

    async def get_by_user(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:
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
    ) -> dict[str, Any]:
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