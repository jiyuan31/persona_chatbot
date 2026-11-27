from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import UserPersona, UserPersonaVersion


class PersonaRepository:
    """The user's assistant persona, kept in the database.

    A database error is raised to the caller. It used to be swallowed, with
    the persona then read from or saved to process memory: a save looked
    successful but was gone after a restart, and a failed read made an
    existing user look new.
    """

    async def get_by_user(
        self,
        user_id: str,
        *,
        session: AsyncSession,
    ) -> dict[str, Any] | None:
        return await self._get_by_user_db(session=session, user_id=user_id)

    async def save_for_user(
        self,
        *,
        user_id: str,
        values: dict[str, Any],
        session: AsyncSession,
        change_source: str = "settings_form",
    ) -> dict[str, Any]:
        return await self._save_for_user_db(
            session=session,
            user_id=user_id,
            values=values,
            change_source=change_source,
        )

    async def _get_by_user_db(
        self,
        *,
        session: AsyncSession,
        user_id: str,
    ) -> dict[str, Any] | None:
        statement = select(UserPersona).where(UserPersona.user_id == user_id)
        result = await session.execute(statement)
        persona = result.scalar_one_or_none()
        if persona is None:
            return None
        return self._to_dict(persona)

    async def _save_for_user_db(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        values: dict[str, Any],
        change_source: str,
    ) -> dict[str, Any]:
        statement = (
            select(UserPersona).where(UserPersona.user_id == user_id).with_for_update()
        )
        result = await session.execute(statement)
        persona = result.scalar_one_or_none()
        now = datetime.now(UTC)

        if persona is None:
            persona = UserPersona(
                user_id=user_id,
                values=deepcopy(values),
                version=1,
                onboarding_completed=True,
            )
            session.add(persona)
            await session.flush()
        else:
            persona.version += 1
            persona.values = deepcopy(values)
            persona.onboarding_completed = True
            persona.updated_at = now
            await session.flush()

        history = UserPersonaVersion(
            persona_id=persona.id,
            version=persona.version,
            values=deepcopy(values),
            change_source=change_source,
            created_at=now,
        )
        session.add(history)
        await session.flush()
        return self._to_dict(persona)

    @staticmethod
    def _to_dict(persona: UserPersona) -> dict[str, Any]:
        return {
            "id": str(persona.id),
            "user_id": persona.user_id,
            "values": deepcopy(persona.values),
            "version": persona.version,
            "onboarding_completed": persona.onboarding_completed,
            "created_at": persona.created_at,
            "updated_at": persona.updated_at,
        }