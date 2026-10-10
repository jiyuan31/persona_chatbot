from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import UserPersona, UserPersonaVersion


class PersonaRepository:
    """Persist persona state in PostgreSQL when available, otherwise use the legacy in-memory fallback."""

    def __init__(self) -> None:
        self._personas_by_user: dict[str, dict[str, Any]] = {}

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

        persona = self._personas_by_user.get(user_id)
        if persona is None:
            return None
        return deepcopy(persona)

    async def save_for_user(
        self,
        *,
        user_id: str,
        values: dict[str, Any],
        session: AsyncSession | None = None,
        change_source: str = "settings_form",
    ) -> dict[str, Any]:
        if session is not None:
            try:
                return await self._save_for_user_db(
                    session=session,
                    user_id=user_id,
                    values=values,
                    change_source=change_source,
                )
            except Exception:
                pass

        existing = self._personas_by_user.get(user_id)
        now = datetime.now(UTC)

        if existing is None:
            persona = {
                "id": str(uuid4()),
                "user_id": user_id,
                "version": 1,
                "values": deepcopy(values),
                "onboarding_completed": True,
                "created_at": now,
                "updated_at": now,
            }
        else:
            persona = {
                **existing,
                "version": existing["version"] + 1,
                "values": deepcopy(values),
                "onboarding_completed": True,
                "updated_at": now,
            }

        self._personas_by_user[user_id] = persona
        return deepcopy(persona)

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