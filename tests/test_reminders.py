"""Reminders: schedule computation (daily, weekly, daylight saving), the
dispatcher's claiming, snooze/skip, user scoping, the no-nagging rule, and
"Remind me ..." in chat, which is only ever a proposal to confirm."""

import asyncio
from uuid import UUID
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.auth.repository import AuthRepository
from backend.conversation.privacy import ConversationPrivacyMode
from backend.database.base import Base
from backend.database.models import Message, Reminder, ReminderDelivery, User
from backend.reminders.models import ReminderExtraction
from backend.reminders.policy import asks_for_reminder, proposal_from_extraction
from backend.reminders.repository import claim, dispatch_once
from backend.reminders.schedule import local_midnight, next_occurrence
from backend.schemas import ChatRequest, ChatResponse
from test_conversation_api import _setup, _teardown

NY = "America/New_York"


def utc(*args):
    return datetime(*args, tzinfo=UTC)


def occurrence(after, *, repeat="daily", days=(), at="08:00", start=date(2026, 10, 1), tz=NY):
    return next_occurrence(
        repeat=repeat,
        days_of_week=list(days),
        time_of_day=at,
        starts_at=local_midnight(start, tz),
        timezone=tz,
        after=after,
    )


# --- Schedule -------------------------------------------------------------


def test_daily_reminder_is_next_at_local_time():
    # 08:00 EDT on Oct 30 is 12:00 UTC; just after it, the next is Oct 31.
    assert occurrence(utc(2026, 10, 30, 11, 0)) == utc(2026, 10, 30, 12, 0)
    assert occurrence(utc(2026, 10, 30, 12, 0)) == utc(2026, 10, 31, 12, 0)
    # Not before its start day.
    assert occurrence(utc(2026, 10, 1), start=date(2026, 10, 20)) == utc(2026, 10, 20, 12, 0)


def test_daily_reminder_stays_at_8_local_across_the_autumn_clock_change():
    # US clocks go back on Sunday 2026-11-01: 08:00 is EDT (UTC-4) on
    # Oct 31 and EST (UTC-5) from Nov 1.
    assert occurrence(utc(2026, 10, 31, 1, 0)) == utc(2026, 10, 31, 12, 0)
    assert occurrence(utc(2026, 10, 31, 12, 0)) == utc(2026, 11, 1, 13, 0)
    assert occurrence(utc(2026, 11, 1, 13, 0)) == utc(2026, 11, 2, 13, 0)


def test_a_time_skipped_by_spring_forward_fires_an_hour_later_local():
    # 2027-03-14 02:30 does not exist in New York; it fires at 03:30 EDT.
    assert occurrence(utc(2027, 3, 14, 0, 0), at="02:30") == utc(2027, 3, 14, 7, 30)
    # The day after, 02:30 EDT again.
    assert occurrence(utc(2027, 3, 14, 8, 0), at="02:30") == utc(2027, 3, 15, 6, 30)


def test_weekly_reminder_uses_its_days():
    # Sunday 2026-11-01 (EST). Mondays and Thursdays at 14:30.
    sunday = utc(2026, 11, 1, 18, 0)
    assert occurrence(sunday, repeat="weekly", days=[0, 3], at="14:30") == utc(2026, 11, 2, 19, 30)
    assert occurrence(utc(2026, 11, 2, 19, 30), repeat="weekly", days=[0, 3], at="14:30") == utc(
        2026, 11, 5, 19, 30
    )
    assert occurrence(sunday, repeat="weekly", days=[], at="14:30") is None


def test_one_off_reminder_whose_time_passed_today_is_tomorrow():
    assert occurrence(utc(2026, 11, 2, 15, 0), repeat="none", start=date(2026, 11, 2)) == utc(
        2026, 11, 3, 13, 0
    )


# --- API and dispatcher ---------------------------------------------------


def reminder_body(**changes):
    body = {
        "kind": "medication",
        "title": "Take my pills",
        "repeat": "daily",
        "time_of_day": "08:00",
        "timezone": NY,
    }
    body.update(changes)
    return body


async def _due(sessions, reminder_id):
    async with sessions() as session:
        row = await session.get(Reminder, UUID(str(reminder_id)))
        return row.next_due_at.replace(tzinfo=UTC), row


async def _tick(sessions, now):
    async with sessions() as session, session.begin():
        return await dispatch_once(session, now)


async def _deliveries(sessions):
    async with sessions() as session:
        return list(
            (await session.execute(select(ReminderDelivery).order_by(ReminderDelivery.due_at))).scalars()
        )


def test_create_list_edit_pause_and_delete(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            created = await client.post("/users/me/reminders", json=reminder_body())
            assert created.status_code == 201, created.text
            reminder = created.json()
            assert reminder["source"] == "settings_form"
            assert reminder["next_due_at"] is not None

            bad = await client.post("/users/me/reminders", json=reminder_body(timezone="Mars/Base"))
            assert bad.status_code == 422
            bad = await client.post("/users/me/reminders", json=reminder_body(time_of_day="25:00"))
            assert bad.status_code == 422

            path = f"/users/me/reminders/{reminder['id']}"
            paused = await client.patch(path, json={"status": "paused"})
            assert paused.json()["status"] == "paused" and paused.json()["next_due_at"] is None
            resumed = await client.patch(path, json={"status": "active", "time_of_day": "09:15"})
            assert resumed.json()["next_due_at"] is not None
            assert resumed.json()["time_of_day"] == "09:15"
            weekly = await client.patch(path, json={"repeat": "weekly", "days_of_week": [4, 1, 4]})
            assert weekly.json()["days_of_week"] == [1, 4]

            listed = await client.get("/users/me/reminders")
            assert [r["id"] for r in listed.json()["reminders"]] == [reminder["id"]]
            assert (await client.delete(path)).status_code == 204
            assert (await client.get("/users/me/reminders")).json()["reminders"] == []
            assert (await client.patch(path, json={"title": "x"})).status_code == 404
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_there_is_one_daily_check_in_and_it_stays_daily(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            first = await client.post(
                "/users/me/reminders",
                json=reminder_body(kind="check_in", title="Chat with me", repeat="weekly", days_of_week=[2]),
            )
            assert first.status_code == 201, first.text
            check_in = first.json()
            assert check_in["title"] == "Mood check-in"
            assert check_in["repeat"] == "daily" and check_in["days_of_week"] == []

            path = f"/users/me/reminders/{check_in['id']}"
            await client.patch(path, json={"status": "paused"})
            # A second check-in turns the same one back on at the new time.
            again = await client.post(
                "/users/me/reminders", json=reminder_body(kind="check_in", time_of_day="19:30")
            )
            assert again.json()["id"] == check_in["id"]
            assert again.json()["status"] == "active" and again.json()["time_of_day"] == "19:30"
            listed = (await client.get("/users/me/reminders")).json()["reminders"]
            assert [r["id"] for r in listed] == [check_in["id"]]

            # Its title and repeat do not change; its time does.
            edited = await client.patch(
                path, json={"title": "Other", "repeat": "none", "time_of_day": "20:00"}
            )
            assert edited.json()["title"] == "Mood check-in"
            assert edited.json()["repeat"] == "daily" and edited.json()["time_of_day"] == "20:00"

            # Another reminder cannot be turned into a check-in.
            pills = (await client.post("/users/me/reminders", json=reminder_body())).json()
            turned = await client.patch(f"/users/me/reminders/{pills['id']}", json={"kind": "check_in"})
            assert turned.status_code == 422
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_check_in_asked_for_in_chat_is_proposed_as_the_daily_check_in():
    now = utc(2026, 11, 2, 12, 0)
    extraction = ReminderExtraction(
        found=True,
        kind="check_in",
        title="Check in with me",
        repeat="weekly",
        days_of_week=[0, 2],
        time_of_day="19:00",
    )
    proposal = proposal_from_extraction(
        extraction, user_message="Check in with me on Mondays and Wednesdays at 7pm", timezone=NY, now=now
    )
    assert proposal["title"] == "Mood check-in"
    assert proposal["repeat"] == "daily" and proposal["days_of_week"] == []


def test_reminders_are_scoped_to_their_user(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            reminder = (await client.post("/users/me/reminders", json=reminder_body())).json()
            due, _ = await _due(sessions, reminder["id"])
            await _tick(sessions, due)
            [delivery] = (await client.get("/users/me/reminders/due")).json()["due"]

            current["user"] = "user-b"
            assert (await client.get("/users/me/reminders")).json()["reminders"] == []
            assert (await client.get("/users/me/reminders/due")).json()["due"] == []
            path = f"/users/me/reminders/{reminder['id']}"
            assert (await client.patch(path, json={"title": "Mine now"})).status_code == 404
            assert (await client.delete(path)).status_code == 404
            answer = await client.post(
                f"/users/me/reminders/deliveries/{delivery['delivery_id']}/response",
                json={"action": "done"},
            )
            assert answer.status_code == 404

            current["user"] = "user-a"
            assert len((await client.get("/users/me/reminders/due")).json()["due"]) == 1
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_dispatch_claims_once_and_advances(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            reminder = (await client.post("/users/me/reminders", json=reminder_body())).json()
            due, _ = await _due(sessions, reminder["id"])
            assert await _tick(sessions, due + timedelta(seconds=20)) == 1
            # A second tick (or worker) at the same time finds nothing to fire.
            assert await _tick(sessions, due + timedelta(seconds=40)) == 0
            [delivery] = await _deliveries(sessions)
            assert delivery.response == "none" and delivery.sent_at is not None
            following, _ = await _due(sessions, reminder["id"])
            assert following == due + timedelta(days=1)

            due_now = (await client.get("/users/me/reminders/due")).json()["due"]
            assert [d["title"] for d in due_now] == ["Take my pills"]
            assert due_now[0]["follow_up"] is False
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_two_workers_reading_the_same_due_time_claim_it_once(tmp_path):
    async def run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'reminders.db'}")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            due = utc(2026, 11, 2, 13, 0)
            async with sessions() as session, session.begin():
                session.add(User(id="user-a"))
                row = Reminder(
                    user_id="user-a",
                    kind="custom",
                    title="Water the plants",
                    repeat="daily",
                    days_of_week=[],
                    time_of_day="08:00",
                    starts_at=local_midnight(date(2026, 11, 1), NY),
                    timezone=NY,
                    next_due_at=due,
                    status="active",
                    source="settings_form",
                )
                session.add(row)
            # Both workers read the same next_due_at before either updates.
            reads = []
            for _ in range(2):
                async with sessions() as worker:
                    reads.append((await worker.get(Reminder, row.id)).next_due_at)
            following = due + timedelta(days=1)
            results = []
            for read in reads:
                async with sessions() as worker, worker.begin():
                    results.append(await claim(worker, row.id, read, following, due))
            assert results == [True, False]
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_reminders_overdue_after_downtime_are_missed_not_sent(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            reminder = (await client.post("/users/me/reminders", json=reminder_body())).json()
            due, _ = await _due(sessions, reminder["id"])
            # The server was down for three days.
            now = due + timedelta(days=3, hours=1)
            assert await _tick(sessions, now) == 1
            [delivery] = await _deliveries(sessions)
            assert delivery.response == "missed" and delivery.sent_at is None
            assert (await client.get("/users/me/reminders/due")).json()["due"] == []
            # It skips ahead to its next future time, not one per missed day.
            following, _ = await _due(sessions, reminder["id"])
            assert following > now and following - now < timedelta(days=1)
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_snooze_shows_it_again_later_and_skip_closes_it(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            reminder = (await client.post("/users/me/reminders", json=reminder_body())).json()
            due, _ = await _due(sessions, reminder["id"])
            await _tick(sessions, due)
            [card] = (await client.get("/users/me/reminders/due")).json()["due"]
            respond = f"/users/me/reminders/deliveries/{card['delivery_id']}/response"

            snoozed = await client.post(respond, json={"action": "snooze", "minutes": 10})
            assert snoozed.json()["response"] == "snoozed"
            assert snoozed.json()["snoozed_until"] is not None
            # Answered once only.
            assert (await client.post(respond, json={"action": "done"})).status_code == 409
            assert (await client.get("/users/me/reminders/due")).json()["due"] == []

            until = datetime.fromisoformat(snoozed.json()["snoozed_until"])
            await _tick(sessions, until - timedelta(minutes=1))
            assert (await client.get("/users/me/reminders/due")).json()["due"] == []
            await _tick(sessions, until + timedelta(seconds=5))
            [again] = (await client.get("/users/me/reminders/due")).json()["due"]
            assert again["delivery_id"] != card["delivery_id"]

            skipped = await client.post(
                f"/users/me/reminders/deliveries/{again['delivery_id']}/response",
                json={"action": "skip"},
            )
            assert skipped.json()["response"] == "skipped"
            assert (await client.get("/users/me/reminders/due")).json()["due"] == []
            # The daily series was not moved by the snooze.
            following, _ = await _due(sessions, reminder["id"])
            assert following == due + timedelta(days=1)
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_an_unanswered_reminder_is_repeated_once_then_left_alone(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            tomorrow = (datetime.now(UTC) + timedelta(days=2)).date().isoformat()
            reminder = (
                await client.post(
                    "/users/me/reminders",
                    json=reminder_body(kind="appointment", title="Dentist", repeat="none", start_date=tomorrow),
                )
            ).json()
            due, _ = await _due(sessions, reminder["id"])
            await _tick(sessions, due)
            [card] = (await client.get("/users/me/reminders/due")).json()["due"]
            assert card["follow_up"] is False

            await _tick(sessions, due + timedelta(minutes=10))
            assert (await client.get("/users/me/reminders/due")).json()["due"][0]["follow_up"] is False
            # One gentle follow-up after 30 minutes...
            await _tick(sessions, due + timedelta(minutes=31))
            [card] = (await client.get("/users/me/reminders/due")).json()["due"]
            assert card["follow_up"] is True
            # ...and then nothing more: closed as missed, never shown again.
            await _tick(sessions, due + timedelta(hours=2, minutes=1))
            assert (await client.get("/users/me/reminders/due")).json()["due"] == []
            for minutes in (180, 600, 3000):
                await _tick(sessions, due + timedelta(minutes=minutes))
            assert (await client.get("/users/me/reminders/due")).json()["due"] == []
            deliveries = await _deliveries(sessions)
            assert [(d.response, d.follow_ups) for d in deliveries] == [("missed", 1)]
            # A one-off reminder is finished once it was shown and closed.
            [listed] = (await client.get("/users/me/reminders")).json()["reminders"]
            assert listed["status"] == "done" and listed["next_due_at"] is None
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_guest_reminders_move_to_the_account():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with sessions() as session, session.begin():
                session.add_all([
                    User(id="guest", account_type="guest"),
                    User(id="account", account_type="account"),
                ])
                await session.flush()
                session.add(
                    Reminder(
                        user_id="guest",
                        kind="check_in",
                        title="Mood check-in",
                        repeat="daily",
                        days_of_week=[],
                        time_of_day="10:00",
                        starts_at=local_midnight(date(2026, 11, 1), NY),
                        timezone=NY,
                        status="active",
                        source="settings_form",
                    )
                )
            async with sessions() as session, session.begin():
                await AuthRepository().merge_guest_into_account(
                    session=session, guest_user_id="guest", account_user_id="account"
                )
            async with sessions() as session:
                owners = (await session.execute(select(Reminder.user_id))).scalars().all()
            assert owners == ["account"]
        finally:
            await engine.dispose()

    asyncio.run(run())


# --- Chat -----------------------------------------------------------------


def test_reminder_requests_are_recognised():
    for message in (
        "Remind me to take my pills at 8 every morning",
        "Can you remind me about the dentist on Friday at 2?",
        "Please set a reminder for my choir practice",
        "Could you set up a daily reminder to drink water at 10?",
        "提醒我明天下午三点看医生",
    ):
        assert asks_for_reminder(message), message
    for message in (
        "That reminds me of my mother.",
        "You remind me of my old teacher.",
        "It reminded me of the war.",
        "Please don't remind me about that.",
        "I missed a dose, should I take two?",
    ):
        assert not asks_for_reminder(message), message


def test_a_proposal_never_adds_numbers_the_user_did_not_say():
    now = utc(2026, 11, 2, 12, 0)
    extraction = ReminderExtraction(
        found=True, kind="medication", title="Take my pills", repeat="daily", time_of_day="08:00"
    )
    proposal = proposal_from_extraction(
        extraction, user_message="Remind me to take my pills at 8 every morning", timezone=NY, now=now
    )
    assert proposal["state"] == "pending" and proposal["title"] == "Take my pills"
    invented = extraction.model_copy(update={"title": "Take 2 tablets"})
    assert (
        proposal_from_extraction(
            invented, user_message="Remind me to take my pills at 8 every morning", timezone=NY, now=now
        )
        is None
    )
    # No clear time: nothing to offer.
    vague = extraction.model_copy(update={"time_of_day": None})
    assert proposal_from_extraction(vague, user_message="remind me", timezone=NY, now=now) is None


MEMORY_CALLS: list = []


def run_chat(monkeypatch, message, *, extracted, privacy_mode=ConversationPrivacyMode.SAVED, history=()):
    """``history``: earlier (role, content, metadata) turns in the conversation."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    calls, extractions = [], []
    MEMORY_CALLS.clear()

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
        return extracted

    async def no_memory(**kwargs):
        # Recorded, not raised: memory offers run in the background, where
        # an exception is only logged.
        MEMORY_CALLS.append(kwargs)
        raise AssertionError("A reminder request is not a memory request.")

    monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
    monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
    monkeypatch.setattr(main, "safety_service", None)
    monkeypatch.setattr(main.chatbot_service, "respond", respond)
    monkeypatch.setattr(main.reminder_extractor, "extract", extract)
    monkeypatch.setattr(main.memory_extractor, "extract", no_memory)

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
                        privacy_mode=privacy_mode,
                    )
                    for role, content, metadata in history:
                        await main.conversation_repository.append(
                            session=session,
                            user_id="user",
                            conversation_id="conversation",
                            role=role,
                            content=content,
                            metadata=metadata,
                        )
                response = await main.chat(
                    ChatRequest(conversation_id="conversation", message=message, timezone=NY),
                    user_id="user",
                    session=session,
                )
                await main.wait_for_background_work()
            async with sessions() as session:
                saved = (await session.execute(select(Reminder))).scalars().all()
        finally:
            await engine.dispose()
        return response, saved

    response, saved = asyncio.run(run())
    return response, saved, calls, extractions


def reminder_notes(call):
    return [item["content"] for item in call["approved_context"] if item["type"] == "reminder_request"]


PILLS = ReminderExtraction(
    found=True, kind="medication", title="Take my pills", repeat="daily", time_of_day="08:00"
)


def test_remind_me_in_chat_is_a_proposal_until_confirmed(monkeypatch):
    response, saved, calls, extractions = run_chat(
        monkeypatch, "Don't forget to remind me to take my pills at 8 every morning", extracted=PILLS
    )
    assert extractions[0]["timezone"] == NY
    assert MEMORY_CALLS == [], "a reminder is not offered as a memory too"
    proposal = response.reminder_proposal
    assert proposal["state"] == "pending" and proposal["title"] == "Take my pills"
    assert response.assistant_message.metadata["reminder_proposal"] == proposal
    # Nothing saved without confirmation, and the reply is told so.
    assert saved == []
    [note] = reminder_notes(calls[0])
    assert "NOT set" in note and "every day at 08:00" in note


def test_a_request_without_a_time_asks_for_just_the_time(monkeypatch):
    # Seen live: "Set me a reminder about a meeting that will have tomorrow at
    # um November 20th" got "would you like to provide those details here?".
    meeting = ReminderExtraction(
        found=False, kind="appointment", title="Meeting", start_date="2099-11-20", time_of_day=None
    )
    response, saved, calls, _ = run_chat(
        monkeypatch, "Set me a reminder about a meeting on November 20th", extracted=meeting
    )
    assert response.reminder_proposal is None and saved == []
    assert "reminder_proposal" not in response.assistant_message.metadata
    assert response.assistant_message.metadata["reminder_outcome"] == "missing_time"
    [note] = reminder_notes(calls[0])
    assert "'Meeting'" in note and "Friday 20 November" in note and "what time" in note
    assert "{" not in note  # every placeholder filled

    # Without a date, it asks for the time alone.
    _, _, calls, _ = run_chat(
        monkeypatch,
        "Set me a reminder to call Margaret",
        extracted=meeting.model_copy(update={"title": "Call Margaret", "start_date": None}),
    )
    [note] = reminder_notes(calls[0])
    assert "about 'Call Margaret', but gave" in note and "and the day" not in note

    # Nothing clear about what it is for: the general question, as before.
    _, _, calls, _ = run_chat(
        monkeypatch, "Set me a reminder", extracted=meeting.model_copy(update={"title": ""})
    )
    assert "not clear what or when" in reminder_notes(calls[0])[0]


ASKED_FOR_TIME = (
    ("user", "Set me a reminder about a meeting on November 20th", None),
    ("assistant", "What time is your meeting on Friday 20 November?", {"reminder_outcome": "missing_time"}),
)


def test_the_answer_to_what_time_gets_the_card(monkeypatch):
    # Seen live: "2:30" got "I have successfully set your reminder" with no
    # card, and nothing on the Reminders page.
    meeting = ReminderExtraction(
        found=True, kind="appointment", title="Meeting", start_date="2099-11-20", time_of_day="14:30"
    )
    response, saved, calls, extractions = run_chat(
        monkeypatch, "2:30", extracted=meeting, history=ASKED_FOR_TIME
    )
    assert extractions, "the time answer is sent to the reminder extractor"
    assert MEMORY_CALLS == [], "a reminder turn is not offered as a memory"
    assert "What time is your meeting" in str(extractions[0]["recent_history"])
    assert response.reminder_proposal["time_of_day"] == "14:30"
    assert saved == []  # still only a card until Confirm
    assert "NOT set" in reminder_notes(calls[0])[0]


def test_a_follow_up_without_a_time_is_not_asked_again(monkeypatch):
    response, _, calls, _ = run_chat(
        monkeypatch,
        "Actually, never mind",
        extracted=ReminderExtraction(found=False, title="Meeting", start_date="2099-11-20"),
        history=ASKED_FOR_TIME,
    )
    assert response.reminder_proposal is None
    [note] = reminder_notes(calls[0])
    assert "Do not ask for the time again" in note and "Never say a reminder is set" in note


def test_an_ordinary_message_after_a_card_is_not_a_reminder(monkeypatch):
    # Only the "what time?" question makes the next message a reminder answer.
    history = (("assistant", "Confirm it below.", {"reminder_outcome": "proposed"}),)
    _, _, calls, extractions = run_chat(
        monkeypatch, "Thanks, 2:30 is fine", extracted=PILLS, history=history
    )
    assert extractions == [] and reminder_notes(calls[0]) == []


def test_no_reminder_is_offered_in_a_private_session(monkeypatch):
    response, saved, calls, extractions = run_chat(
        monkeypatch,
        "Remind me to take my pills at 8 every morning",
        extracted=PILLS,
        privacy_mode=ConversationPrivacyMode.EPHEMERAL,
    )
    assert extractions == [] and saved == []
    assert response.reminder_proposal is None
    assert "private session" in reminder_notes(calls[0])[0]


def test_confirming_and_dismissing_a_chat_proposal(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            proposal = {
                "state": "pending", "kind": "medication", "title": "Take my pills",
                "repeat": "daily", "days_of_week": [], "time_of_day": "08:00",
                "start_date": "2026-11-02", "timezone": NY,
            }
            ids = {}
            for mode in ("saved", "ephemeral"):
                conversation_id = (await client.post("/conversations", json={"privacy_mode": mode})).json()["id"]
                async with sessions() as session, session.begin():
                    reply = await main.conversation_repository.append(
                        session=session, user_id="user-a", conversation_id=conversation_id,
                        role="assistant", content="A card below asks you to confirm.",
                        metadata={"reminder_proposal": proposal},
                    )
                ids[mode] = reply["id"]

            body = reminder_body(start_date=None)
            private = await client.post(
                "/users/me/reminders", json={**body, "proposal_message_id": ids["ephemeral"]}
            )
            assert private.status_code == 403

            current["user"] = "user-b"
            stolen = await client.post("/users/me/reminders", json={**body, "proposal_message_id": ids["saved"]})
            assert stolen.status_code == 404
            current["user"] = "user-a"

            confirmed = await client.post("/users/me/reminders", json={**body, "proposal_message_id": ids["saved"]})
            assert confirmed.status_code == 201 and confirmed.json()["source"] == "chat"
            again = await client.post("/users/me/reminders", json={**body, "proposal_message_id": ids["saved"]})
            assert again.status_code == 409
            dismiss = await client.post(f"/users/me/reminders/proposals/{ids['saved']}/dismiss")
            assert dismiss.status_code == 409
            async with sessions() as session:
                message = await session.get(Message, UUID(ids["saved"]))
                assert message.message_metadata["reminder_proposal"]["state"] == "accepted"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_check_in_reminder_migration_renames_only_check_ins():
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, text

    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "20261208_35_mood_check_in_reminder.py"
    spec = importlib.util.spec_from_file_location("check_in_reminder_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE reminders (id INTEGER PRIMARY KEY, kind TEXT, title TEXT)")
        connection.exec_driver_sql(
            "INSERT INTO reminders (kind, title) VALUES "
            "('check_in', 'Daily check-in'), ('custom', 'Daily check-in'), ('check_in', 'Call Ann')"
        )
        titles = lambda: [r[0] for r in connection.execute(text("SELECT title FROM reminders ORDER BY id"))]
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        assert titles() == ["Mood check-in", "Daily check-in", "Call Ann"]
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert titles() == ["Daily check-in", "Daily check-in", "Call Ann"]
