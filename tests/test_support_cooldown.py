"""The cooldown between support offers holds however many replies came after
the last one. It used to be read from the latest 30 replies only, so a
chatty user (or a test run) pushed it out of view and was offered again
within hours."""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.database.models import Message
from backend.gmmar.caregiving import (
    NUDGE_COOLDOWN,
    STRAIN_RUN,
    MoodRecord,
    SupportKind,
    SupportNudge,
    decide_support_nudge,
)
from backend.gmmar.session_modes import SessionType
from backend.conversation.privacy import ConversationPrivacyMode

NOW = datetime(2026, 10, 28, 12, tzinfo=UTC)


def strained_run():
    return [MoodRecord(strained=True, nudged=False, created_at=NOW - timedelta(minutes=i + 1)) for i in range(5)]


def decide(last_nudge_at):
    return decide_support_nudge(
        strained_now=True,
        recent=strained_run(),
        now=NOW,
        user_message="I'm so tired of everything.",
        session_type=SessionType.TALK,
        last_nudge_at=last_nudge_at,
    )


def test_a_recent_offer_blocks_even_when_it_is_not_among_the_recent_turns():
    assert decide(None) == SupportNudge.RUN
    assert decide(NOW - timedelta(hours=5)) is None
    assert decide(NOW - NUDGE_COOLDOWN - timedelta(minutes=1)) == SupportNudge.RUN


def test_the_last_offer_is_found_after_more_than_30_replies(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        now = datetime.now(UTC)
        async with sessions() as session:
            async with session.begin():
                for conversation_id, mode in (("saved", ConversationPrivacyMode.SAVED), ("private", ConversationPrivacyMode.EPHEMERAL)):
                    await main.conversation_repository.create(
                        session=session, user_id="user", conversation_id=conversation_id, privacy_mode=mode
                    )
                # Support was raised five hours ago...
                session.add(
                    Message(
                        conversation_id="saved",
                        user_id="user",
                        role="assistant",
                        content="I am glad to talk about what might help whenever you would like.",
                        message_metadata={"low_mood": True, "support_nudge": "run", "support_kind": "wellbeing"},
                        created_at=now - timedelta(hours=5),
                    )
                )
                # ...then 40 low replies, more than the 30 the turn history reads.
                for minutes in range(40, 0, -1):
                    session.add(
                        Message(
                            conversation_id="saved",
                            user_id="user",
                            role="assistant",
                            content="That sounds hard.",
                            message_metadata={"low_mood": True},
                            created_at=now - timedelta(minutes=minutes),
                        )
                    )

            async with session.begin():
                recent = await main.conversation_repository.recent_assistant_metadata(
                    session=session, user_id="user", since=now - timedelta(days=7)
                )
            assert not any(metadata.get("support_nudge") for metadata, _ in recent)

            nudge = await main._support_nudge_for(
                session=session,
                user_id="user",
                user_message="I'm so tired of everything.",
                session_type=SessionType.TALK,
                kind=SupportKind.WELLBEING,
            )
            assert nudge is None  # still within the cooldown

            # An offer only in a private session does not count.
            async with session.begin():
                await session.execute(
                    Message.__table__.update()
                    .where(Message.content.like("I am glad%"))
                    .values(conversation_id="private")
                )
            nudge = await main._support_nudge_for(
                session=session,
                user_id="user",
                user_message="I'm so tired of everything.",
                session_type=SessionType.TALK,
                kind=SupportKind.WELLBEING,
            )
            assert nudge == SupportNudge.RUN
        await engine.dispose()

    asyncio.run(run())


def test_the_thresholds_are_unchanged():
    assert STRAIN_RUN == 3
    assert NUDGE_COOLDOWN == timedelta(days=3)
