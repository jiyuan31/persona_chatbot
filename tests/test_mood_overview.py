"""Replies can see the moods the user chose when they ask how they have been
(backend/mood/overview.py), never their check-in notes or the assistant's
guesses, and only while Mood tracking is on."""

import asyncio
from datetime import UTC, datetime, timedelta

from backend.database.models import MoodCheckIn
from backend.mood.overview import asks_about_own_mood, mood_overview_note
from backend.schemas import ChatResponse
from test_conversation_api import _setup, _teardown

NY = "America/New_York"


def test_questions_about_their_own_mood_are_recognised():
    for message in (
        "Have I been feeling better this week?",
        "How have I been feeling lately?",
        "Am I doing any better than last week?",
        "How has my mood been?",
        "What do my check-ins say?",
        "我最近心情怎么样？",
    ):
        assert asks_about_own_mood(message), message
    for message in (
        "I've been feeling down this week.",
        "I feel better today.",
        "How are you?",
        "My grandson has been feeling better.",
    ):
        assert not asks_about_own_mood(message), message


def test_the_note_lists_only_what_they_chose():
    check_ins = [
        (datetime(2026, 12, 9, 14, 0, tzinfo=UTC), "sad"),
        (datetime(2026, 12, 7, 14, 0, tzinfo=UTC), "lonely"),
    ]
    chosen = [(datetime(2026, 12, 10, 3, 0, tzinfo=UTC), "okay")]
    content = mood_overview_note(check_ins, chosen, timezone=NY)["content"]
    lines = content.split("\n")
    assert lines[1] == "- Wednesday, December 9, 10:00 pm: doing okay (mood button in chat)"
    assert lines[2] == "- Wednesday, December 9, 9:00 am: sad (Mood check-in)"
    assert lines[3] == "- Monday, December 7, 9:00 am: lonely (Mood check-in)"
    assert "their check-in notes and your own guesses are not included" in content
    assert "Never diagnose" in content and "talking to someone they trust or their doctor" in content


def test_with_no_moods_the_reply_says_so_and_never_guesses():
    content = mood_overview_note([], [], timezone=NY)["content"]
    assert "have not chosen a mood" in content and "Never guess" in content


def test_a_question_about_their_mood_gets_their_check_ins(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        calls = []
        searches = []
        tracking = {"on": True}

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        async def respond(**kwargs):
            calls.append(kwargs)
            return ChatResponse(message="You chose sad twice this week.")

        async def search(**kwargs):
            searches.append(kwargs)
            return []

        async def mood_tracking_enabled(**kwargs):
            return tracking["on"]

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.knowledge_service, "search", search)
        monkeypatch.setattr(main.memory_repository, "is_mood_tracking_enabled", mood_tracking_enabled)
        monkeypatch.setattr(main, "safety_service", None)
        try:
            created = await client.post("/conversations", json={"title": "Chat"})
            conversation = created.json()["id"]
            async with sessions() as session:
                async with session.begin():
                    session.add(
                        MoodCheckIn(
                            user_id="user-a",
                            feeling="sad",
                            note="Missing Harold today.",
                            created_at=datetime.now(UTC) - timedelta(days=1),
                        )
                    )

            def mood_notes(call):
                return [c for c in call["approved_context"] if c["type"] == "user_mood"]

            await client.post("/chat", json={"conversation_id": conversation, "message": "Have I been feeling better this week?", "timezone": NY})
            content = mood_notes(calls[-1])[0]["content"]
            assert "sad (Mood check-in)" in content
            assert "Harold" not in content  # the note stays theirs
            assert searches == []  # their own record, not a health question

            await client.post("/chat", json={"conversation_id": conversation, "message": "I watered my tomatoes.", "timezone": NY})
            assert not mood_notes(calls[-1])

            tracking["on"] = False
            await client.post("/chat", json={"conversation_id": conversation, "message": "How have I been feeling lately?", "timezone": NY})
            off = mood_notes(calls[-1])[0]["content"]
            assert "Mood tracking is off" in off and "sad" not in off
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
