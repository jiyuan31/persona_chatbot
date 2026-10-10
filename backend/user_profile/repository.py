from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4


class UserProfileRepository:
    """Temporary in-memory storage for each user's profile settings."""

    def __init__(self) -> None:
        """Create an empty repository for user profile records."""
        self._profiles: dict[str, dict[str, Any]] = {}

    async def get_by_user(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:
        """Return the saved profile record for the user, if one exists."""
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
        """Persist a new or updated user profile record."""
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
        """Delete the saved profile record for a user and indicate whether it existed."""
        return self._profiles.pop(user_id, None) is not None