"""In-memory storage for each user's configured assistant persona."""

from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4


class PersonaRepository:
    def __init__(self) -> None:
        self._personas_by_user: dict[
            str,
            dict[str, Any],
        ] = {}

    async def get_by_user(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:
        persona = self._personas_by_user.get(user_id)

        if persona is None:
            return None

        return deepcopy(persona)

    async def save_for_user(
        self,
        *,
        user_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any]:
        existing = self._personas_by_user.get(user_id)

        if existing is None:
            persona = {
                "id": str(uuid4()),
                "user_id": user_id,
                "version": 1,
                "values": deepcopy(values),
                "onboarding_completed": True,
                "created_at": datetime.now(UTC),
                "updated_at": datetime.now(UTC),
            }
        else:
            persona = {
                **existing,
                "version": existing["version"] + 1,
                "values": deepcopy(values),
                "onboarding_completed": True,
                "updated_at": datetime.now(UTC),
            }

        self._personas_by_user[user_id] = persona

        return deepcopy(persona)