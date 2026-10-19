from copy import deepcopy
from datetime import UTC, datetime, timedelta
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

    async def merge_guest_into_account(
        self,
        *,
        guest_user_id: str,
        account_user_id: str,
    ) -> None:
        """Keep an existing account profile, otherwise transfer the guest profile."""
        if guest_user_id == account_user_id:
            return
        guest_profile = self._profiles.get(guest_user_id)
        if guest_profile is not None and account_user_id not in self._profiles:
            guest_profile = self._profiles.pop(guest_user_id)
            guest_profile["user_id"] = account_user_id
            guest_profile["updated_at"] = datetime.now(UTC)
            self._profiles[account_user_id] = guest_profile

    async def delete_expired_profiles(self, retention_days: int) -> None:
        cutoff = datetime.now(UTC) - timedelta(days=retention_days)
        expired = []
        for user_id, profile in self._profiles.items():
            updated_at = profile["updated_at"]
            if updated_at.tzinfo is None:
                updated_at = updated_at.replace(tzinfo=UTC)
            if updated_at < cutoff:
                expired.append(user_id)
        for user_id in expired:
            self._profiles.pop(user_id, None)