"""In-memory persistence for each user's profile and onboarding details."""

from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4


class UserProfileRepository:
    """
    Temporary in-memory repository.

    Replace this with a PostgreSQL implementation later.
    """

    def __init__(self) -> None:
        self._profiles: dict[str, dict[str, Any]] = {}

    async def get_by_user(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:
        profile = self._profiles.get(user_id)

        if profile is None:
            return None

        return deepcopy(profile)

    async def save_for_user(
        self,
        *,
        user_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any]:
        now = datetime.now(UTC)
        existing = self._profiles.get(user_id)

        if existing is None:
            profile = {
                "id": str(uuid4()),
                "user_id": user_id,
                "version": 1,
                "values": deepcopy(values),
                "onboarding_completed": True,
                "created_at": now,
                "updated_at": now,
            }
        else:
            profile = {
                **existing,
                "version": existing["version"] + 1,
                "values": deepcopy(values),
                "onboarding_completed": True,
                "updated_at": now,
            }

        self._profiles[user_id] = profile

        return deepcopy(profile)

    async def delete_by_user(
        self,
        user_id: str,
    ) -> bool:
        return self._profiles.pop(user_id, None) is not None