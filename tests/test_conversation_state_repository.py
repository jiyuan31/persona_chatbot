import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.conversation.repository import ConversationRepository
from backend.database.base import Base
from backend.database.models import ConversationStateRecord
from backend.gmmar.models import GMMARStage
from backend.gmmar.state_repository import ConversationStateRepository


async def _database():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as session:
        async with session.begin():
            for user_id, conversation_id in (("alice", "a-1"), ("bob", "b-1")):
                await ConversationRepository().create(
                    session=session,
                    user_id=user_id,
                    conversation_id=conversation_id,
                )
    return engine, sessions


def test_state_is_stored_and_survives_a_new_repository():
    async def run():
        engine, sessions = await _database()
        repository = ConversationStateRepository(session_factory=sessions)

        state = await repository.get(user_id="alice", conversation_id="a-1")
        assert state.greeted is False
        state.current_stage = GMMARStage.RECOMMEND
        state.awaiting_advice_permission = True
        await repository.save(user_id="alice", conversation_id="a-1", state=state)
        state.current_stage = GMMARStage.ASK
        await repository.save(user_id="alice", conversation_id="a-1", state=state)

        # A new repository has no memory of its own: as after a restart,
        # or in another worker.
        restarted = ConversationStateRepository(session_factory=sessions)
        loaded = await restarted.get(user_id="alice", conversation_id="a-1")
        assert loaded.current_stage == GMMARStage.ASK
        assert loaded.awaiting_advice_permission is True
        assert restarted._states == {}

        async with sessions() as session:
            record = await session.get(ConversationStateRecord, "a-1")
            assert record.version == 2
        await engine.dispose()

    asyncio.run(run())


def test_mark_greeted_is_stored():
    async def run():
        engine, sessions = await _database()
        repository = ConversationStateRepository(session_factory=sessions)
        await repository.mark_greeted(user_id="alice", conversation_id="a-1")

        loaded = await ConversationStateRepository(session_factory=sessions).get(
            user_id="alice", conversation_id="a-1"
        )
        assert loaded.greeted is True
        assert loaded.current_stage == GMMARStage.GREETING
        await engine.dispose()

    asyncio.run(run())


def test_parallel_reads_use_their_own_sessions():
    # The turn analysis reads the state in a task beside the safety check.
    async def run():
        engine, sessions = await _database()
        repository = ConversationStateRepository(session_factory=sessions)
        state = await repository.get(user_id="alice", conversation_id="a-1")
        state.greeted = True
        await repository.save(user_id="alice", conversation_id="a-1", state=state)

        results = await asyncio.gather(
            *(
                repository.get(user_id="alice", conversation_id="a-1")
                for _ in range(5)
            )
        )
        assert all(result.greeted for result in results)
        await engine.dispose()

    asyncio.run(run())


def test_no_state_is_written_for_someone_elses_conversation():
    async def run():
        engine, sessions = await _database()
        repository = ConversationStateRepository(session_factory=sessions)

        # /conversations/start accepts any id.
        await repository.mark_greeted(user_id="alice", conversation_id="b-1")
        await repository.mark_greeted(user_id="alice", conversation_id="missing")

        async with sessions() as session:
            rows = (await session.execute(select(ConversationStateRecord))).scalars().all()
        assert rows == []
        # The owner still gets their own state.
        state = await repository.get(user_id="bob", conversation_id="b-1")
        assert state.greeted is False
        await engine.dispose()

    asyncio.run(run())


def test_reading_another_users_state_gives_a_fresh_state():
    async def run():
        engine, sessions = await _database()
        repository = ConversationStateRepository(session_factory=sessions)
        state = await repository.get(user_id="bob", conversation_id="b-1")
        state.current_stage = GMMARStage.RECOMMEND
        await repository.save(user_id="bob", conversation_id="b-1", state=state)

        other = await repository.get(user_id="alice", conversation_id="b-1")
        assert other.current_stage != GMMARStage.RECOMMEND
        await engine.dispose()

    asyncio.run(run())


def test_without_a_factory_state_stays_in_memory():
    async def run():
        repository = ConversationStateRepository()
        state = await repository.get(user_id="alice", conversation_id="a-1")
        state.greeted = True
        await repository.save(user_id="alice", conversation_id="a-1", state=state)
        assert (await repository.get(user_id="alice", conversation_id="a-1")).greeted

    asyncio.run(run())
