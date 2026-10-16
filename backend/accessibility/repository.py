from copy import deepcopy
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import UserAccessibilityPreferences
from .definition import get_accessibility_defaults


class AccessibilityRepository:
    async def get_by_user(
        self,
        *,
        session: AsyncSession,
        user_id: str,
    ) -> dict[str, Any] | None:
        result = await session.execute(
            select(UserAccessibilityPreferences).where(
                UserAccessibilityPreferences.user_id == user_id
            )
        )
        preferences = result.scalar_one_or_none()
        if preferences is None:
            return None
        return self._to_dict(preferences)

    async def save_for_user(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any]:
        result = await session.execute(
            select(UserAccessibilityPreferences)
            .where(UserAccessibilityPreferences.user_id == user_id)
            .with_for_update()
        )
        preferences = result.scalar_one_or_none()
        if preferences is None:
            preferences = UserAccessibilityPreferences(
                user_id=user_id,
                values=deepcopy(values),
                version=1,
            )
            session.add(preferences)
        else:
            preferences.values = deepcopy(values)
            preferences.version += 1
        await session.flush()
        return self._to_dict(preferences)

    @staticmethod
    def defaults() -> dict[str, Any]:
        return get_accessibility_defaults()

    @staticmethod
    def _to_dict(preferences: UserAccessibilityPreferences) -> dict[str, Any]:
        return {
            "id": str(preferences.id),
            "user_id": preferences.user_id,
            "values": deepcopy(preferences.values),
            "version": preferences.version,
        }