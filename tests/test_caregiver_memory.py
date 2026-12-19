"""Caregiver mode, phase 4: memories about the person the user cares for."""

import asyncio
import json
from uuid import UUID

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.conversation.repository import ConversationRepository
from backend.database.base import Base
from backend.memory.extractor import MemoryExtractor
from backend.memory.models import (
    MemoryCandidate,
    MemoryExtractionResult,
    MemorySensitivity,
    MemorySubject,
    MemoryType,
)
from backend.memory.policy import candidate_is_allowed
from backend.memory.repository import MemoryRepository, MemoryValueNotAllowed
from backend.memory.retrieval import (
    render_memory_context,
    select_memories_for_prompt,
)


def care_candidate(**overrides):
    values = {
        "memory_type": MemoryType.ROUTINE,
        "key": "evening_routine",
        "value": "Gets restless in the late afternoon",
        "confidence": 0.95,
        "sensitivity": MemorySensitivity.LOW,
        "explicitly_stated": True,
        "suitable_for_long_term_memory": True,
        "subject": MemorySubject.CARE_RECIPIENT,
    }
    values.update(overrides)
    return MemoryCandidate(**values)


# --- policy ------------------------------------------------------------------------

def test_care_recipient_memory_needs_a_caregiver():
    assert candidate_is_allowed(care_candidate(), caregiver=True)
    assert not candidate_is_allowed(care_candidate(), caregiver=False)
    assert not candidate_is_allowed(care_candidate())


def test_self_memories_are_unchanged_for_caregivers():
    own = care_candidate(subject=MemorySubject.SELF, value="Prefers short answers")
    assert candidate_is_allowed(own)
    assert candidate_is_allowed(own, caregiver=True)


def test_care_recipient_memory_excludes_conditions_and_incidents():
    for value in (
        "Has dementia",
        "Was diagnosed with Parkinson's",
        "Fell in the bathroom last week",
        "Went to hospital in March",
        "Gets aggressive at bedtime",
        "Takes Donepezil at night",
    ):
        assert not candidate_is_allowed(care_candidate(value=value), caregiver=True), value


def test_care_recipient_memory_excludes_user_only_types():
    for memory_type in (MemoryType.GOAL, MemoryType.REJECTED_SUGGESTION):
        assert not candidate_is_allowed(
            care_candidate(memory_type=memory_type), caregiver=True
        )


def test_high_sensitivity_is_still_rejected():
    assert not candidate_is_allowed(
        care_candidate(sensitivity=MemorySensitivity.HIGH), caregiver=True
    )


# --- retrieval -----------------------------------------------------------------------

MEMORIES = [
    {"id": "1", "memory_type": "stable_preference", "key": "reply_length", "value": "Prefers short answers", "subject": "self"},
    {"id": "2", "memory_type": "routine", "key": "evening_routine", "value": "Gets restless in the late afternoon", "subject": "care_recipient"},
]


def test_care_recipient_memories_are_used_only_for_caregivers():
    without = select_memories_for_prompt(memories=MEMORIES, user_message="hi")
    assert [item["id"] for item in without] == ["1"]
    with_care = select_memories_for_prompt(
        memories=MEMORIES, user_message="hi", include_care_recipient=True
    )
    assert {item["id"] for item in with_care} == {"1", "2"}


def test_prompt_labels_who_each_memory_is_about():
    selected = select_memories_for_prompt(
        memories=MEMORIES, user_message="hi", include_care_recipient=True
    )
    rendered = json.loads(render_memory_context(selected).split("\n", 1)[1])
    about = {item["key"]: item["about"] for item in rendered}
    assert about == {
        "reply_length": "the user",
        "evening_routine": "the person the user cares for",
    }


# --- extractor -------------------------------------------------------------------------

class FakeRouter:
    def __init__(self):
        self.calls = []

    async def generate_structured(self, **kwargs):
        self.calls.append(kwargs)

        class Routed:
            value = MemoryExtractionResult()

        return Routed()


def extract(caregiver_context):
    router = FakeRouter()
    asyncio.run(
        MemoryExtractor(router=router).extract(
            user_message="Mum likes the radio on at bedtime.",
            recent_history=[],
            existing_memories=[],
            caregiver_context=caregiver_context,
        )
    )
    return router.calls[0]


def test_extractor_allows_care_recipient_memories_only_with_caregiver_context():
    plain = extract(None)
    assert "care_recipient" not in plain["system_instruction"]
    assert "caregiver_profile" not in json.loads(plain["contents"])

    caregiver = extract("RELEVANT USER-PROVIDED PROFILE\n- Person the user cares for: A parent")
    assert "care_recipient" in caregiver["system_instruction"]
    assert "Never propose for the care recipient" in caregiver["system_instruction"]
    assert "A parent" in json.loads(caregiver["contents"])["caregiver_profile"]


# --- repository --------------------------------------------------------------------------

def test_repository_keeps_subjects_apart():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        conversations = ConversationRepository()
        repository = MemoryRepository()

        async with sessions() as session:
            async with session.begin():
                await conversations.ensure_user(session=session, user_id="u")
                await conversations.ensure_conversation(
                    session=session, user_id="u", conversation_id="c"
                )
                message = await conversations.append(
                    session=session,
                    user_id="u",
                    conversation_id="c",
                    role="user",
                    content="Bedtime notes.",
                )

            async def offer_and_confirm(candidate):
                async with session.begin():
                    created = await repository.create_candidate(
                        session=session,
                        user_id="u",
                        conversation_id="c",
                        source_message_id=message["id"],
                        candidate=candidate,
                    )
                    await repository.decide(
                        session=session,
                        user_id="u",
                        memory_id=UUID(created["id"]),
                        confirm=True,
                    )
                return created

            care = await offer_and_confirm(
                care_candidate(key="bedtime", value="Likes the radio on at bedtime")
            )
            own = await offer_and_confirm(
                care_candidate(
                    key="bedtime",
                    value="Goes to bed at 11",
                    subject=MemorySubject.SELF,
                )
            )

            async with session.begin():
                active = await repository.get_active(session=session, user_id="u")
                by_subject = {item["subject"]: item for item in active}
                # Same key, different subjects: confirming one did not
                # supersede the other.
                assert set(by_subject) == {"self", "care_recipient"}
                assert by_subject["care_recipient"]["id"] == care["id"]
                assert by_subject["self"]["id"] == own["id"]
                # Stored at least medium sensitivity.
                assert by_subject["care_recipient"]["sensitivity"] == "medium"
                assert by_subject["self"]["sensitivity"] == "low"
                found = await repository.find_current_by_key(
                    session=session,
                    user_id="u",
                    key="bedtime",
                    subject=MemorySubject.CARE_RECIPIENT,
                )
                assert found["id"] == care["id"]
        await engine.dispose()

    asyncio.run(run())


def test_editing_a_care_memory_keeps_its_stricter_rule():
    """An edit cannot put a condition or incident into a memory about the
    person cared for ("Has dementia"), which adding it would refuse; the
    same words in the user's own memory follow only the general rules."""

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        conversations = ConversationRepository()
        repository = MemoryRepository()

        async with sessions() as session:
            async with session.begin():
                await conversations.ensure_user(session=session, user_id="u")
                await conversations.ensure_conversation(session=session, user_id="u", conversation_id="c")
                message = await conversations.append(
                    session=session, user_id="u", conversation_id="c", role="user", content="Notes."
                )

            async def confirmed(candidate):
                async with session.begin():
                    created = await repository.create_candidate(
                        session=session,
                        user_id="u",
                        conversation_id="c",
                        source_message_id=message["id"],
                        candidate=candidate,
                    )
                    await repository.decide(
                        session=session, user_id="u", memory_id=UUID(created["id"]), confirm=True
                    )
                return UUID(created["id"])

            care = await confirmed(care_candidate(key="bedtime", value="Likes the radio on at bedtime"))
            own = await confirmed(
                care_candidate(key="walks", value="Walks after lunch", subject=MemorySubject.SELF)
            )

            for value in ("Has dementia", "Fell in the bathroom last week", "Was in hospital in May"):
                try:
                    async with session.begin():
                        await repository.update_value(session=session, user_id="u", memory_id=care, value=value)
                except MemoryValueNotAllowed:
                    pass
                else:
                    raise AssertionError(f"edit to {value!r} was kept")

            async with session.begin():
                active = {item["id"]: item for item in await repository.get_active(session=session, user_id="u")}
                assert active[str(care)]["value"] == "Likes the radio on at bedtime"

                edited = await repository.update_value(
                    session=session, user_id="u", memory_id=care, value="Likes the radio on low at bedtime"
                )
                assert edited["value"] == "Likes the radio on low at bedtime"
                # The user's own memory is not held to the care-recipient rule.
                mine = await repository.update_value(
                    session=session, user_id="u", memory_id=own, value="Was in hospital in May"
                )
                assert mine["value"] == "Was in hospital in May"
        await engine.dispose()

    asyncio.run(run())


def test_pending_care_offers_hidden_for_non_caregivers_and_forget_by_subject():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        conversations = ConversationRepository()
        repository = MemoryRepository()

        async with sessions() as session:
            async with session.begin():
                await conversations.ensure_user(session=session, user_id="u")
                await conversations.ensure_conversation(
                    session=session, user_id="u", conversation_id="c"
                )
                message = await conversations.append(
                    session=session,
                    user_id="u",
                    conversation_id="c",
                    role="user",
                    content="Notes.",
                )
                for candidate in (
                    care_candidate(key="radio", value="Likes the radio on at bedtime"),
                    care_candidate(
                        key="reply_length",
                        value="Prefers short answers",
                        subject=MemorySubject.SELF,
                    ),
                ):
                    await repository.create_candidate(
                        session=session,
                        user_id="u",
                        conversation_id="c",
                        source_message_id=message["id"],
                        candidate=candidate,
                    )

            async with session.begin():
                # Gap 1: a care offer is not shown once the user is no
                # longer a caregiver (the default), only while they are.
                shown = await repository.get_pending(session=session, user_id="u", limit=5)
                assert [item["subject"] for item in shown] == ["self"]
                shown = await repository.get_pending(
                    session=session, user_id="u", limit=5, include_care_recipient=True
                )
                assert {item["subject"] for item in shown} == {"self", "care_recipient"}

            async with session.begin():
                # "Forget what I saved about the person you care for."
                deleted = await repository.delete_all(
                    session=session,
                    user_id="u",
                    subject=MemorySubject.CARE_RECIPIENT,
                )
                assert deleted == 1
                left = await repository.get_pending(
                    session=session, user_id="u", limit=5, include_care_recipient=True
                )
                assert [item["subject"] for item in left] == ["self"]
        await engine.dispose()

    asyncio.run(run())
