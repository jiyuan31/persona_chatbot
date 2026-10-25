"""Caregiver mode, phase 7: "Help caring for someone" conversations."""

import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.conversation.greeting import render_greeting
from backend.conversation.repository import ConversationRepository
from backend.database.base import Base
from backend.gmmar.analyzer import CARE_FOCUS_NOTE, caregiver_profile_context
from backend.gmmar.initiative import FollowUpFrequency
from backend.gmmar.session_modes import SessionType
from backend.schemas import ConversationCreateRequest, ConversationSummary
from backend.user_profile.definition import get_profile_defaults

CAREGIVER = {
    **get_profile_defaults(),
    "caregiver_role": "caregiver",
    "care_recipient_relationship": "parent",
}


def greeting(focus, frequency=FollowUpFrequency.SOMETIMES, session_type=SessionType.TALK):
    return render_greeting(
        session_type=session_type,
        assistant_name="Mei",
        preferred_name="Ann",
        follow_up_frequency=frequency,
        local_hour=9,
        focus=focus,
    )


def test_care_conversations_get_a_caregiving_greeting():
    assert "person you care for" in greeting("care") or "loved one" in greeting("care")
    assert greeting("care").startswith("Good morning, Ann. I'm Mei.")
    quiet = greeting("care", FollowUpFrequency.ONLY_WHEN_NEEDED)
    assert "person you care for" in quiet and "?" not in quiet


def test_other_greetings_are_unchanged():
    assert greeting("self") == render_greeting(
        session_type=SessionType.TALK,
        assistant_name="Mei",
        preferred_name="Ann",
        follow_up_frequency=FollowUpFrequency.SOMETIMES,
        local_hour=9,
    )
    # Only free talk has a caregiving greeting.
    assert "care for" not in greeting("care", session_type=SessionType.JOURNAL)


def test_care_focus_sets_the_expected_subject_for_caregivers_only():
    plain = caregiver_profile_context(CAREGIVER)
    focused = caregiver_profile_context(CAREGIVER, care_focus=True)
    assert CARE_FOCUS_NOTE not in plain
    assert focused == plain + CARE_FOCUS_NOTE
    assert caregiver_profile_context(
        {**CAREGIVER, "caregiver_role": "self"}, care_focus=True
    ) is None


def test_focus_is_accepted_stored_and_listed():
    assert ConversationCreateRequest().focus == "self"
    assert ConversationCreateRequest(focus="care").focus == "care"

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        repository = ConversationRepository()
        async with sessions() as session, session.begin():
            care = await repository.create(session=session, user_id="u", focus="care")
            own = await repository.create(session=session, user_id="u")
            await repository.append(
                session=session,
                user_id="u",
                conversation_id=care.id,
                role="user",
                content="Mum keeps getting up at night.",
            )
            await repository.append(
                session=session,
                user_id="u",
                conversation_id=own.id,
                role="user",
                content="Hello.",
            )
            rows = await repository.list_for_user(session=session, user_id="u", limit=10, offset=0)
        await engine.dispose()
        return care, own, rows

    care, own, rows = asyncio.run(run())
    assert care.focus == "care" and own.focus == "self"
    focus_by_id = {row["id"]: ConversationSummary(**row).focus for row in rows}
    assert focus_by_id == {care.id: "care", own.id: "self"}
