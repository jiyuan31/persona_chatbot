import asyncio
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.activity.models import ActivityReadiness, ActivitySelection
from backend.activity.repository import ActivityRepository
from backend.activity.service import ActivityService
from backend.database.base import Base
from backend.database.models import (
    Activity,
    ActivityMedia,
    Conversation,
    User,
)


class FakeSelector:
    def __init__(self, activity_id: str):
        self.activity_id = activity_id

    async def select(self, **_kwargs):
        return ActivitySelection(
            activity_id=self.activity_id,
            personalized_intro="One optional activity you could consider.",
            concise_reason="Matches the request.",
        )


def test_service_uses_catalog_instructions_and_validates_selected_id():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        now = datetime.now(UTC)

        async with sessions() as session:
            async with session.begin():
                session.add(User(id="user"))
                session.add(Conversation(id="conversation", user_id="user"))
                session.add(
                    Activity(
                        id="reviewed_activity",
                        title="Reviewed activity",
                        category="movement",
                        locale="en-SG",
                        status="approved",
                        summary="A fixed catalog summary.",
                        duration_text="Short",
                        intensity="light",
                        instructions=["Exact reviewed instruction."],
                        precautions=["Exact reviewed precaution."],
                        stop_conditions=["Exact reviewed stop condition."],
                        eligibility_rules={},
                        reviewer="Qualified reviewer",
                        reviewed_at=now,
                        version=3,
                    )
                )
                session.add(
                    ActivityMedia(
                        activity_id="reviewed_activity",
                        media_type="image",
                        media_url="/media/activities/reviewed/demo.png",
                        alt_text="Reviewed demonstration image.",
                        review_status="approved",
                        reviewer="Qualified reviewer",
                        reviewed_at=now,
                    )
                )

            service = ActivityService(
                repository=ActivityRepository(),
                selector=FakeSelector("reviewed_activity"),
            )
            result = await service.recommend(
                session=session,
                user_id="user",
                conversation_id="conversation",
                user_message="Suggest a movement activity.",
                locale="en-SG",
                readiness=ActivityReadiness(),
            )

            assert result.card is not None
            assert result.card.instructions == [
                "Exact reviewed instruction."
            ]
            assert result.card.precautions == [
                "Exact reviewed precaution."
            ]

            invalid_service = ActivityService(
                repository=ActivityRepository(),
                selector=FakeSelector("invented_activity"),
            )
            invalid_result = await invalid_service.recommend(
                session=session,
                user_id="user",
                conversation_id="conversation",
                user_message="Suggest a movement activity.",
                locale="en-SG",
                readiness=ActivityReadiness(),
            )
            assert invalid_result.card is None
            assert invalid_result.unavailable

        await engine.dispose()

    asyncio.run(run())
