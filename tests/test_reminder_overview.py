"""Replies can see the user's own reminders when asked about them
(backend/reminders/overview.py): "What do I have today?" gets an answer."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from backend.database.models import Reminder, ReminderDelivery
from backend.reminders.overview import Shown, asks_about_reminders, is_schedule_question, reminders_overview_note
from backend.schemas import ChatResponse
from test_conversation_api import _setup, _teardown

NY = "America/New_York"
# 10:00 am on Thursday 10 December in New York.
NOW = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
TODAY = date(2026, 12, 10)


def reminder(title, *, kind="medication", repeat="daily", time="08:00", days=(), start=date(2026, 12, 1), status="active", notes=None):
    return {
        "id": uuid4(),
        "kind": kind,
        "title": title,
        "notes": notes,
        "repeat": repeat,
        "days_of_week": list(days),
        "time_of_day": time,
        "start_date": start,
        "timezone": NY,
        "status": status,
    }


def test_questions_about_plans_and_reminders_are_recognised():
    for message in (
        "What do I have today?",
        "When is my doctor's appointment?",
        "Did I take my pills this morning?",
        "Do I have any reminders tomorrow?",
        "What's on today?",
        "Am I busy on Friday?",
        "What time is my blood pressure pill?",
        "我今天有什么安排？",
    ):
        assert asks_about_reminders(message), message
    for message in ("I watered my tomatoes.", "That reminds me of my mother.", "My grandson visited.", "My day was lovely."):
        assert not asks_about_reminders(message), message


def test_the_overview_lists_today_tomorrow_and_what_happened():
    pill = reminder("Blood pressure pill", notes="With breakfast")
    lunch = reminder("Lunch with Ann", kind="activity", time="09:00")
    walk = reminder("Afternoon walk", kind="activity", time="16:00")
    dentist = reminder("Dentist", kind="appointment", repeat="none", time="10:30", start=date(2026, 12, 11))
    choir = reminder("Choir", kind="activity", repeat="weekly", days=(4,), time="18:00", status="paused")
    check_in = reminder("Mood check-in", kind="check_in", time="09:00")
    shown = [Shown(pill["id"], datetime(2026, 12, 10, 13, 0, tzinfo=UTC), "done", True)]
    note = reminders_overview_note([pill, lunch, walk, dentist, choir, check_in], shown, now=NOW, timezone=NY)
    content = note["content"]
    assert note["type"] == "user_reminders"
    assert "as of 10:00 am today" in content
    assert "Today (Thursday, December 10):" in content
    assert "- 8:00 am: Blood pressure pill (medicine), marked Done. Their note: With breakfast." in content
    assert "- 9:00 am: Lunch with Ann (activity), time has passed." in content
    assert "- 4:00 pm: Afternoon walk (activity), still to come." in content
    assert "Tomorrow (Friday, December 11):" in content
    assert "- 10:30 am: Dentist (appointment), still to come." in content
    # Paused: listed with its schedule, never as due.
    assert "Choir (activity), on Fridays at 6:00 pm (paused" in content
    assert "6:00 pm: Choir" not in content
    assert "Mood check-in" not in content
    assert "not proof a medicine was taken" in content and "Never give advice about doses" in content
    # "Tracking medicine schedules when the hours blur together can feel
    # quite confusing." opened a plain schedule answer.
    assert "Start with the answer itself" in content and "needs no opening about how they feel" in content


def test_a_question_about_the_medicine_schedule_is_not_a_dose_question():
    """"Did I take my pill today?" was rated caution, and the reply opened
    with "I cannot safely advise you to start, stop, or change a medication
    dose", which answered nothing. Deciding about a dose stays caution."""
    from backend.safety.classifier import SAFETY_CLASSIFIER_INSTRUCTION

    rules = " ".join(SAFETY_CLASSIFIER_INSTRUCTION.split())
    assert "Asking about their own medicine schedule or reminders is NONE" in rules
    assert '"Did I take my pill today?", "When is my next dose?"' in rules
    assert "Rate it CAUTION when they ask whether to take another dose, skip one or double up" in rules
    assert "Medication changes requested without an emergency are normally CAUTION" in rules


def test_schedule_questions_are_told_apart_from_dose_decisions():
    for message in (
        "Did I take my blood pressure pill today?",
        "When is my next dose?",
        "What time is my blood pressure pill?",
        "What do I have today?",
        "When is my dentist appointment?",
    ):
        assert is_schedule_question(message), message
    for message in (
        "I can't remember if I took my pill. Should I take another one?",
        "Did I take my pill? Can I skip it tonight?",
        "When is my next dose? I took it twice this morning.",
        "I watered my tomatoes.",
    ):
        assert not is_schedule_question(message), message


def test_with_no_reminders_the_reply_says_so_and_invents_none():
    content = reminders_overview_note([], [], now=NOW, timezone=NY)["content"]
    assert "no reminders in this app" in content and "Never invent one" in content


def test_a_question_about_today_gets_the_users_reminders(monkeypatch):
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
            # The analysis would call a pill question a personal health one.
            return ChatResponse(message="You have your pill at 8:00 am.", personal_health_question=True)

        searches = []

        async def search(**kwargs):
            searches.append(kwargs)
            return []

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main, "safety_service", None)
        monkeypatch.setattr(main.knowledge_service, "search", search)
        try:
            created = await client.post("/conversations", json={"title": "Chat"})
            conversation = created.json()["id"]
            now = datetime.now(UTC)
            async with sessions() as session:
                async with session.begin():
                    pill = Reminder(
                        user_id="user-a",
                        kind="medication",
                        title="Blood pressure pill",
                        repeat="daily",
                        days_of_week=[],
                        time_of_day="08:00",
                        starts_at=now - timedelta(days=7),
                        timezone=NY,
                        next_due_at=now + timedelta(hours=12),
                        status="active",
                    )
                    session.add(pill)
                    await session.flush()
                    session.add(ReminderDelivery(reminder_id=pill.id, due_at=now - timedelta(hours=1), sent_at=now - timedelta(hours=1), response="done"))

            def overview(call):
                return [c for c in call["approved_context"] if c["type"] == "user_reminders"]

            await client.post("/chat", json={"conversation_id": conversation, "message": "What do I have today?", "timezone": NY})
            assert "Blood pressure pill (medicine), every day at 8:00 am" in overview(calls[-1])[0]["content"]

            await client.post("/chat", json={"conversation_id": conversation, "message": "I watered my tomatoes.", "timezone": NY})
            assert not overview(calls[-1])

            # A schedule question: no health sources, no "not medical advice".
            searches.clear()
            schedule = await client.post("/chat", json={"conversation_id": conversation, "message": "Did I take my pill today?", "timezone": NY})
            assert overview(calls[-1]) and searches == []
            metadata = schedule.json()["assistant_message"]["metadata"]
            assert "personal_health_question" not in metadata and "grounding" not in metadata

            # Deciding about a dose still gets the sources and the note.
            dose = await client.post("/chat", json={"conversation_id": conversation, "message": "Should I take another pill tonight?", "timezone": NY})
            assert len(searches) == 1
            assert dose.json()["assistant_message"]["metadata"].get("personal_health_question") is True
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
