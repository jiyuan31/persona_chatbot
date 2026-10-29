"""Storing something on purpose: "Can you remember that...?" in chat is saved
before the reply (which then says truthfully what happened), and a memory
can be typed in on the Memories page. What may never be stored is refused."""

import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.gmmar.session_modes import SessionType
from backend.memory.models import (
    MemoryCandidate,
    MemoryExtractionResult,
    MemorySensitivity,
    MemoryType,
)
from backend.memory.policy import asks_to_remember, candidate_is_allowed
from backend.schemas import ChatRequest, ChatResponse
from test_conversation_api import _setup, _teardown


def candidate(value="Prefers short answers", *, key="preferred_response_length", **changes):
    fields = dict(
        memory_type=MemoryType.STABLE_PREFERENCE,
        key=key,
        value=value,
        confidence=0.95,
        sensitivity=MemorySensitivity.LOW,
        explicitly_stated=True,
        suitable_for_long_term_memory=True,
    )
    fields.update(changes)
    return MemoryCandidate(**fields)


def test_requests_to_remember_are_recognised():
    for message in (
        "Can you remember that I prefer short answers?",
        "Could you keep in mind that my mom likes the radio on at bedtime?",
        "Please remember that I take my coffee black.",
        "I like tea. Remember that.",
        "Don't forget I have choir on Tuesdays.",
        "请记住我喜欢喝茶",
    ):
        assert asks_to_remember(message), message
    for message in (
        "I remember when we went to the beach.",
        "I can't remember where I put my keys.",
        "Do you remember what I said?",
        "Remember when you told me about sleep?",
        "Please don't remember this.",
        "My mom doesn't remember my name anymore.",
    ):
        assert not asks_to_remember(message), message


def test_a_request_settles_usefulness_but_not_what_may_never_be_stored():
    unsure = candidate(confidence=0.6, explicitly_stated=False, suitable_for_long_term_memory=False)
    assert not candidate_is_allowed(unsure)
    assert candidate_is_allowed(unsure, requested=True)
    assert not candidate_is_allowed(candidate(sensitivity=MemorySensitivity.HIGH), requested=True)
    assert not candidate_is_allowed(
        candidate("Takes metformin every morning", key="morning_routine"), requested=True
    )


def run_chat(monkeypatch, messages, *, extracted, memory_enabled=True, session_type="talk"):
    """Send ``messages`` in one conversation; returns (responses, model calls, extractions)."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    calls, extractions, responses = [], [], []

    async def get_persona(_user_id, session=None):
        return {"values": {}, "onboarding_completed": True}

    async def get_avatar(_user_id, session=None):
        return {"source": "none"}

    async def get_profile(_user_id):
        return None

    async def respond(**kwargs):
        calls.append(kwargs)
        return ChatResponse(message="A reply.")

    async def extract(**kwargs):
        extractions.append(kwargs)
        if isinstance(extracted, Exception):
            raise extracted
        return MemoryExtractionResult(candidates=extracted)

    monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
    monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
    monkeypatch.setattr(main, "safety_service", None)
    monkeypatch.setattr(main.chatbot_service, "respond", respond)
    monkeypatch.setattr(main.memory_extractor, "extract", extract)

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with sessions() as session:
                async with session.begin():
                    await main.conversation_repository.create(
                        session=session,
                        user_id="user",
                        conversation_id="conversation",
                        session_type=SessionType(session_type),
                    )
                    if not memory_enabled:
                        await main.memory_repository.set_enabled(
                            session=session, user_id="user", enabled=False
                        )
                for message in messages:
                    responses.append(
                        await main.chat(
                            ChatRequest(conversation_id="conversation", message=message),
                            user_id="user",
                            session=session,
                        )
                    )
                    await main.wait_for_background_work()
                memories = await main.list_my_memories(user_id="user", session=session)
        finally:
            await engine.dispose()
        return memories

    memories = asyncio.run(run())
    return responses, calls, extractions, memories


def notes(call):
    return [item["content"] for item in call["approved_context"] if item["type"] == "memory_request"]


def test_a_request_to_remember_is_saved_before_the_reply(monkeypatch):
    responses, calls, extractions, memories = run_chat(
        monkeypatch,
        ["Can you remember that I prefer short answers?"],
        extracted=[candidate(confidence=0.7, suitable_for_long_term_memory=False)],
    )
    # Extracted once, as a request; no "Remember this?" offer afterwards.
    assert [e.get("requested") for e in extractions] == [True]
    assert [m.value for m in responses[0].saved_memories] == ["Prefers short answers"]
    assert responses[0].memory_candidates == []
    assert [m.value for m in memories.memories] == ["Prefers short answers"]
    # The reply is told it was saved, so it can say so truthfully.
    [note] = notes(calls[0])
    assert "saved it to their memories" in note and '"Prefers short answers"' in note
    # And the new memory is already in the reply's memory context.
    memory_context = [i for i in calls[0]["approved_context"] if i["type"] == "confirmed_user_memories"]
    assert "Prefers short answers" in memory_context[0]["content"]


def test_asking_again_says_it_is_already_remembered(monkeypatch):
    responses, calls, _, memories = run_chat(
        monkeypatch,
        ["Please remember I prefer short answers.", "Remember that I prefer short answers."],
        extracted=[candidate()],
    )
    assert responses[1].saved_memories == []
    assert "already remember" in notes(calls[1])[0]
    assert len(memories.memories) == 1


def test_a_request_for_something_that_may_not_be_stored_is_refused_honestly(monkeypatch):
    responses, calls, _, memories = run_chat(
        monkeypatch,
        ["Can you remember that I take metformin every morning?"],
        extracted=[candidate("Takes metformin every morning", key="medication", sensitivity=MemorySensitivity.HIGH)],
    )
    assert responses[0].saved_memories == []
    assert memories.memories == []
    assert "Do not say you noted, saved or will remember it" in notes(calls[0])[0]
    assert "cannot be kept" in notes(calls[0])[0]


def test_unclear_requests_and_outages_save_nothing(monkeypatch):
    _, calls, _, memories = run_chat(monkeypatch, ["Remember that."], extracted=[])
    assert memories.memories == []
    assert "not clear what to keep" in notes(calls[0])[0]

    _, calls, _, memories = run_chat(
        monkeypatch, ["Can you remember that I prefer short answers?"], extracted=RuntimeError("down")
    )
    assert memories.memories == []
    assert "could not be saved" in notes(calls[0])[0]
    assert "Do not say you noted, saved or will remember it" in notes(calls[0])[0]


def test_when_extraction_fails_a_never_stored_request_is_still_refused(monkeypatch):
    # Seen live: a model returned invalid output for a message about a medicine.
    _, calls, _, memories = run_chat(
        monkeypatch,
        ["Could you keep in mind that I take metformin every morning?"],
        extracted=RuntimeError("invalid structured output"),
    )
    assert memories.memories == []
    assert "cannot be kept" in notes(calls[0])[0]


def test_with_memory_off_nothing_is_extracted_and_the_reply_says_why(monkeypatch):
    _, calls, extractions, memories = run_chat(
        monkeypatch,
        ["Can you remember that I prefer short answers?"],
        extracted=[candidate()],
        memory_enabled=False,
    )
    assert extractions == []
    assert memories.memories == []
    assert "memory is turned off" in notes(calls[0])[0]


def test_journaling_does_not_save_memories_but_explains_where_to_keep_it(monkeypatch):
    _, calls, extractions, _ = run_chat(
        monkeypatch,
        ["Please remember that I walk every morning."],
        extracted=[candidate()],
        session_type="journal",
    )
    assert extractions == []
    assert "during a reflection" in notes(calls[0])[0]


def test_other_messages_are_not_treated_as_requests(monkeypatch):
    _, calls, extractions, _ = run_chat(
        monkeypatch, ["I remember when we went to the beach."], extracted=[]
    )
    assert notes(calls[0]) == []
    assert [e.get("requested", False) for e in extractions] == [False]


def test_a_memory_can_be_added_on_the_memories_page(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        profile = {"values": None}

        async def get_profile(_user_id):
            return {"values": profile["values"]} if profile["values"] else None

        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        try:
            added = await client.post("/users/me/memories", json={"value": "  Tea,  not coffee "})
            assert added.status_code == 201
            assert added.json()["value"] == "Tea, not coffee"
            topic = await client.post(
                "/users/me/memories",
                json={"value": "My late husband", "memory_type": "avoided_topic"},
            )
            assert topic.status_code == 201
            listed = (await client.get("/users/me/memories")).json()["memories"]
            # Kept as typed (no "Added …:" label), and neither replaced the other.
            assert sorted(m["value"] for m in listed) == ["My late husband", "Tea, not coffee"]

            refused = await client.post("/users/me/memories", json={"value": "I take metformin daily"})
            assert refused.status_code == 422
            assert refused.json()["detail"]["code"] == "MEMORY_NOT_ALLOWED"
            assert (
                await client.post(
                    "/users/me/memories", json={"value": "Back from holiday", "memory_type": "temporary_context"}
                )
            ).status_code == 422

            # About the person they care for: caregivers only, same rules.
            about = {"value": "Likes the radio on at bedtime", "subject": "care_recipient", "memory_type": "routine"}
            assert (await client.post("/users/me/memories", json=about)).status_code == 422
            profile["values"] = {"caregiver_role": "caregiver"}
            assert (await client.post("/users/me/memories", json=about)).status_code == 201
            falls = {**about, "value": "Fell twice last month"}
            assert (await client.post("/users/me/memories", json=falls)).status_code == 422

            # Other users never see them.
            current["user"] = "user-b"
            assert (await client.get("/users/me/memories")).json()["memories"] == []
            await client.put("/users/me/memory-settings", json={"memory_enabled": False})
            off = await client.post("/users/me/memories", json={"value": "Likes tea"})
            assert off.status_code == 409
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
