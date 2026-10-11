import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.activity.repository import ActivityRepository
from backend.database.base import Base
from backend.database.models import (
    Activity,
    ActivityInteraction,
    ActivityMedia,
    Conversation,
    User,
)


def test_repository_only_returns_reviewed_activities_with_reviewed_images():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        now = datetime.now(UTC)

        async with sessions() as session:
            async with session.begin():
                session.add(User(id="user"))
                session.add(
                    Conversation(id="conversation", user_id="user")
                )
                session.add_all(
                    [
                        Activity(
                            id="eligible",
                            title="Reviewed movement",
                            category="movement",
                            locale="en-SG",
                            status="approved",
                            summary="Reviewed summary.",
                            intensity="light",
                            instructions=["Reviewed instruction."],
                            precautions=[],
                            stop_conditions=["Stop if unwell."],
                            eligibility_rules={},
                            reviewer="Qualified reviewer",
                            reviewed_at=now,
                            version=1,
                        ),
                        Activity(
                            id="draft",
                            title="Draft movement",
                            category="movement",
                            locale="en-SG",
                            status="draft",
                            summary="Not eligible.",
                            intensity="light",
                            reviewer=None,
                            reviewed_at=None,
                            version=1,
                        ),
                        Activity(
                            id="expired",
                            title="Expired movement",
                            category="movement",
                            locale="en-SG",
                            status="approved",
                            summary="Expired review.",
                            intensity="light",
                            reviewer="Qualified reviewer",
                            reviewed_at=now - timedelta(days=90),
                            review_due_at=now - timedelta(days=1),
                            version=1,
                        ),
                        Activity(
                            id="no-media",
                            title="No demonstration",
                            category="movement",
                            locale="en-SG",
                            status="approved",
                            summary="No reviewed demo.",
                            intensity="light",
                            reviewer="Qualified reviewer",
                            reviewed_at=now,
                            version=1,
                        ),
                    ]
                )
                session.add(
                    ActivityMedia(
                        activity_id="eligible",
                        media_type="image",
                        media_url="/media/activities/reviewed/demo.png",
                        alt_text="Reviewed demonstration",
                        review_status="approved",
                        reviewer="Qualified reviewer",
                        reviewed_at=now,
                        display_order=1,
                    )
                )
                session.add(
                    ActivityInteraction(
                        user_id="user",
                        conversation_id="conversation",
                        activity_id="eligible",
                        activity_version=1,
                        action="declined",
                        created_at=now,
                    )
                )

            async with session.begin():
                repository = ActivityRepository()
                visible = await repository.list_approved(
                    session=session,
                    locale="en-SG",
                    user_id="other-user",
                )
                declined = await repository.list_approved(
                    session=session,
                    locale="en-SG",
                    user_id="user",
                )

            assert [item["id"] for item in visible] == ["eligible"]
            assert declined == []

        await engine.dispose()

    asyncio.run(run())
