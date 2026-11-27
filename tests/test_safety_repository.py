import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.database.models import SafetyEvent, User
from backend.safety.models import SafetyAssessment, SafetyCategory, SafetyLevel
from backend.safety.repository import SafetyEventRepository

ASSESSMENT = SafetyAssessment(level=SafetyLevel.URGENT, category=SafetyCategory.SELF_HARM, source="test")


def test_a_safety_event_is_stored():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as session, session.begin():
            session.add(User(id="user-a"))
            await session.flush()
            stored = await SafetyEventRepository().record(
                user_id="user-a", conversation_id=None, assessment=ASSESSMENT, session=session
            )
            assert stored is not None and stored["level"] == "urgent"
            assert len((await session.execute(select(SafetyEvent))).scalars().all()) == 1
        await engine.dispose()

    asyncio.run(run())


def test_a_failed_write_is_logged_and_does_not_stop_the_turn(caplog):
    """No table to write to: the caller's turn goes on, and the failure is
    logged with the level and category (it used to be hidden in memory)."""

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as session, session.begin():
            stored = await SafetyEventRepository().record(
                user_id="user-a", conversation_id=None, assessment=ASSESSMENT, session=session
            )
            assert stored is None
        await engine.dispose()

    with caplog.at_level(logging.ERROR, logger="backend.safety.repository"):
        asyncio.run(run())
    [record] = caplog.records
    assert "level=urgent" in record.getMessage()
    assert "category=self_harm" in record.getMessage()
