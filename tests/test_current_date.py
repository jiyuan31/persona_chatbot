"""Every reply knows today's date and time where the user is
(backend/conversation/clock.py), so "Which date today?" gets an answer."""

import asyncio
from datetime import UTC, datetime

from backend.conversation.clock import current_date_note
from backend.schemas import ChatResponse
from test_conversation_api import _setup, _teardown

# 05:30 UTC on 10 December: just after midnight in New York, afternoon in Shanghai.
NOW = datetime(2026, 12, 10, 5, 30, tzinfo=UTC)


def test_the_date_and_time_are_the_users_own():
    note = current_date_note(NOW, "America/New_York")
    assert note["type"] == "current_date"
    assert "For the user it is now Thursday, December 10, 2026, 12:30 am (America/New_York)." in note["content"]
    evening = current_date_note(datetime(2026, 12, 10, 1, 15, tzinfo=UTC), "America/New_York")["content"]
    assert "Wednesday, December 9, 2026, 8:15 pm" in evening
    assert "Thursday, December 10, 2026, 1:30 pm" in current_date_note(NOW, "Asia/Shanghai")["content"]


def test_without_a_time_zone_only_the_date_is_given_with_a_caution():
    for zone in (None, "", "Not/AZone"):
        content = current_date_note(NOW, zone)["content"]
        assert "Today is Thursday, December 10, 2026 (UTC" in content
        assert "if they ask the time, say you can't tell" in content


def test_every_reply_is_given_the_date(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        calls = []

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        async def respond(**kwargs):
            calls.append(kwargs)
            return ChatResponse(message="Today is Thursday, December 10.")

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main, "safety_service", None)
        try:
            created = await client.post("/conversations", json={"title": "Chat"})
            answer = await client.post(
                "/chat",
                json={
                    "conversation_id": created.json()["id"],
                    "message": "Which date today?",
                    "timezone": "America/New_York",
                },
            )
            assert answer.status_code == 200
            notes = [c for c in calls[-1]["approved_context"] if c["type"] == "current_date"]
            assert len(notes) == 1 and "(America/New_York)" in notes[0]["content"]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
