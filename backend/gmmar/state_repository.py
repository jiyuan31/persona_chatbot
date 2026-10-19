import asyncio
from copy import deepcopy

from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import ConversationStateRecord
from .models import ConversationState, GMMARStage


class ConversationStateRepository:
    """Stores per-user conversation states in PostgreSQL when available, otherwise in memory."""

    def __init__(self) -> None:
        self._states: dict[tuple[str, str], ConversationState] = {}
        self._lock = asyncio.Lock()

    async def get(
        self,
        *,
        user_id: str,
        conversation_id: str,
        session: AsyncSession | None = None,
    ) -> ConversationState:
        if session is not None:
            try:
                return await self._get_db(
                    session=session,
                    user_id=user_id,
                    conversation_id=conversation_id,
                )
            except Exception:
                pass

        key = (user_id, conversation_id)
        async with self._lock:
            state = self._states.get(key)
            if state is None:
                state = ConversationState()
                self._states[key] = state
            return deepcopy(state)

    async def save(
        self,
        *,
        user_id: str,
        conversation_id: str,
        state: ConversationState,
        session: AsyncSession | None = None,
    ) -> None:
        if session is not None:
            try:
                await self._save_db(
                    session=session,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    state=state,
                )
                return
            except Exception:
                pass

        key = (user_id, conversation_id)
        async with self._lock:
            self._states[key] = deepcopy(state)

    async def forget(self, *, user_id: str, conversation_id: str) -> None:
        """Drop the in-memory copy (used when a private conversation is purged)."""
        async with self._lock:
            self._states.pop((user_id, conversation_id), None)

    async def mark_greeted(
        self,
        *,
        user_id: str,
        conversation_id: str,
        session: AsyncSession | None = None,
    ) -> None:
        state = await self.get(
            user_id=user_id,
            conversation_id=conversation_id,
            session=session,
        )
        state.greeted = True
        state.current_stage = GMMARStage.GREETING
        await self.save(
            user_id=user_id,
            conversation_id=conversation_id,
            state=state,
            session=session,
        )

    async def _get_db(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
    ) -> ConversationState:
        record = await session.get(ConversationStateRecord, conversation_id)
        if record is None:
            return ConversationState()
        if record.user_id != user_id:
            raise PermissionError("Conversation state does not belong to user.")
        return ConversationState.model_validate(record.state)

    async def _save_db(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        state: ConversationState,
    ) -> None:
        record = await session.get(ConversationStateRecord, conversation_id)
        values = state.model_dump(mode="json")

        if record is None:
            record = ConversationStateRecord(
                conversation_id=conversation_id,
                user_id=user_id,
                state=deepcopy(values),
                version=1,
            )
            session.add(record)
        else:
            if record.user_id != user_id:
                raise PermissionError("Conversation state does not belong to user.")
            record.state = deepcopy(values)
            record.version += 1

        await session.flush()


conversation_state_repository = ConversationStateRepository()
