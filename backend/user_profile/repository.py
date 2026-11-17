from copy import deepcopy
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..database.models import UserProfile
from ..database.session import async_session_factory
from .definition import upgrade_retired_choices


class UserProfileRepository:
    """Stores each user's profile settings in the user_profiles table.

    Each call opens its own session, so callers do not need one. A guest's
    profile moves to their account in AuthRepository.merge_guest_into_account,
    and is removed with the guest user by the cascade on users.id.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession] = async_session_factory,
    ) -> None:
        self._session_factory = session_factory

    async def get_by_user(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:
        """Return the saved profile record for the user, if one exists."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(UserProfile).where(UserProfile.user_id == user_id)
            )
            profile = result.scalar_one_or_none()
            if profile is None:
                return None
            return self._to_dict(profile)

    async def save_for_user(
        self,
        *,
        user_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any]:
        """Persist a new or updated user profile record."""
        async with self._session_factory() as session:
            async with session.begin():
                result = await session.execute(
                    select(UserProfile)
                    .where(UserProfile.user_id == user_id)
                    .with_for_update()
                )
                profile = result.scalar_one_or_none()
                if profile is None:
                    profile = UserProfile(
                        user_id=user_id,
                        values=deepcopy(values),
                        version=1,
                        onboarding_completed=True,
                    )
                    session.add(profile)
                else:
                    profile.values = deepcopy(values)
                    profile.version += 1
                    profile.onboarding_completed = True
                await session.flush()
                await session.refresh(profile)
                return self._to_dict(profile)

    async def delete_by_user(
        self,
        user_id: str,
    ) -> bool:
        """Delete the saved profile record for a user and indicate whether it existed."""
        async with self._session_factory() as session:
            async with session.begin():
                result = await session.execute(
                    select(UserProfile).where(UserProfile.user_id == user_id)
                )
                profile = result.scalar_one_or_none()
                if profile is None:
                    return False
                await session.delete(profile)
                return True

    @staticmethod
    def _to_dict(profile: UserProfile) -> dict[str, Any]:
        return {
            "id": str(profile.id),
            "user_id": profile.user_id,
            "version": profile.version,
            # Read with the current answers, so About you shows one chosen
            # (migration 20261117_29 also rewrites the stored ones).
            "values": upgrade_retired_choices(deepcopy(profile.values)),
            "onboarding_completed": profile.onboarding_completed,
            "created_at": profile.created_at,
            "updated_at": profile.updated_at,
        }
