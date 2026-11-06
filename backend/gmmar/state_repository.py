import asyncio
import logging
from copy import deepcopy

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..database.models import Conversation, ConversationStateRecord
from ..database.session import async_session_factory
from .models import ConversationState, GMMARStage

logger = logging.getLogger(__name__)


class ConversationStateRepository:
    """Stores each conversation's GMMAR state (stage, pending offers, ...).

    With a ``session_factory`` (the app's shared repository below) the state
    is kept in the ``conversation_states`` table, so it survives a restart
    and is the same for every worker. Each read and write opens its own short
    session: the turn analysis reads the state in a task running beside the
    safety check, and two tasks must never share one session. A caller that
    already holds a session may pass it instead, and the work joins that
    session's transaction.

    Without a factory (most unit tests) the state is kept in process memory.

    Rows are removed with their conversation (``ConversationRepository``
    deletes them, and the foreign key cascades) and moved to an account at
    sign-in (``auth/repository.py``).
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self.session_factory = session_factory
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
            return await self._get_db(
                session=session,
                user_id=user_id,
                conversation_id=conversation_id,
            )
        if self.session_factory is not None:
            try:
                async with self.session_factory() as own_session:
                    return await self._get_db(
                        session=own_session,
                        user_id=user_id,
                        conversation_id=conversation_id,
                    )
            except Exception:
                # The turn goes on from a fresh state rather than failing.
                logger.warning(
                    "Reading conversation state failed; using a fresh state.",
                    exc_info=True,
                )
                return ConversationState()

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
            await self._save_db(
                session=session,
                user_id=user_id,
                conversation_id=conversation_id,
                state=state,
            )
            return
        if self.session_factory is not None:
            try:
                async with self.session_factory() as own_session:
                    async with own_session.begin():
                        await self._save_db(
                            session=own_session,
                            user_id=user_id,
                            conversation_id=conversation_id,
                            state=state,
                        )
            except Exception:
                # Losing one state update must not lose the reply.
                logger.warning("Saving conversation state failed.", exc_info=True)
            return

        key = (user_id, conversation_id)
        async with self._lock:
            self._states[key] = deepcopy(state)

    async def forget(self, *, user_id: str, conversation_id: str) -> None:
        """Drop the in-memory copy (used when a private conversation is purged).

        A stored row is deleted with the conversation itself.
        """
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
            # The first save creates the row, so check the conversation is
            # the user's: /conversations/start takes any id, and a row made
            # for someone else's conversation would lock its owner out.
            conversation = await session.get(Conversation, conversation_id)
            if conversation is None or conversation.user_id != user_id:
                raise PermissionError("Conversation does not belong to user.")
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


conversation_state_repository = ConversationStateRepository(
    session_factory=async_session_factory,
)
