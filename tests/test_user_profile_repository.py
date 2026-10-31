import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.database.models import User
from backend.user_profile.repository import UserProfileRepository


def test_profile_is_saved_versioned_and_kept_by_a_new_repository():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as session:
            async with session.begin():
                session.add(User(id="user-1", account_type="guest"))

        repository = UserProfileRepository(session_factory=sessions)
        assert await repository.get_by_user("user-1") is None

        first = await repository.save_for_user(
            user_id="user-1",
            values={"preferred_name": "Ann"},
        )
        second = await repository.save_for_user(
            user_id="user-1",
            values={"preferred_name": "Annie"},
        )

        # A fresh repository (like a restarted or second worker) sees it.
        reloaded = await UserProfileRepository(
            session_factory=sessions
        ).get_by_user("user-1")

        assert first["version"] == 1
        assert second["id"] == first["id"]
        assert second["version"] == 2
        assert second["onboarding_completed"] is True
        assert reloaded["values"] == {"preferred_name": "Annie"}
        assert reloaded["version"] == 2

        assert await repository.delete_by_user("user-1") is True
        assert await repository.get_by_user("user-1") is None
        assert await repository.delete_by_user("user-1") is False
        await engine.dispose()

    asyncio.run(run())
