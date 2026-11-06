"""The reminders report (backend/reminders/report.py) and the return-rate
report (backend/conversation/report.py): counts only, from stored times and
outcomes."""

import asyncio
from collections import Counter
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.conversation.report import UserActivity, format_report as format_returns, load_activity
from backend.conversation.report import summarize as summarize_returns
from backend.database.base import Base
from backend.database.models import Conversation, Message, User
from backend.reminders.report import DeliveryRecord, format_report as format_reminders
from backend.reminders.report import summarize as summarize_reminders


def due(day: int, kind: str = "medication", response: str = "done", follow_ups: int = 0, pushes: int = 0):
    return DeliveryRecord(kind, response, follow_ups, pushes, datetime(2026, 11, day, 9, tzinfo=UTC))


def test_reminder_outcomes_are_shares_of_the_answered_ones():
    records = [
        due(2, response="done", pushes=1),
        due(2, response="done", follow_ups=1),  # answered after the gentle repeat
        due(3, response="missed", follow_ups=1),
        due(3, response="skipped"),
        due(4, response="snoozed"),  # its next showing is another row
        due(4, response="none"),  # still waiting
        due(10, kind="appointment", response="done", pushes=1),
    ]

    report = summarize_reminders(records, set_from=Counter({"chat": 2, "settings_form": 1}))

    medicine = report["by_kind"]["medication"]
    assert (medicine["due"], medicine["closed"]) == (6, 4)
    assert medicine["done_rate"] == 0.5
    assert medicine["missed_rate"] == 0.25
    assert medicine["done_after_repeat"] == 1
    assert (medicine["snoozed"], medicine["waiting"]) == (1, 1)
    overall = report["overall"]
    assert overall["done_rate_with_notification"] == 1.0  # 2 of 2 notified were done
    assert overall["done_rate_without_notification"] == round(1 / 3, 4)
    assert list(report["by_week"]) == ["2026-11-02", "2026-11-09"]
    text = format_reminders(report)
    assert "medicine" in text and "Reminders set from a chat reply: 2" in text


def test_the_reminders_report_says_when_there_is_nothing_yet():
    assert format_reminders(summarize_reminders([])) == "No reminders have come due yet."


def active(kind: str, *days: int) -> UserActivity:
    user = UserActivity(account_type=kind)
    for day in days:
        user.days.add(date(2026, 10, day))
    user.messages_by_week[date(2026, 9, 28)] = len(days)
    return user


def test_return_rates_count_only_users_old_enough_to_tell():
    today = date(2026, 11, 1)
    activity = {
        "back-next-day": active("guest", 1, 2),
        "back-in-week-3": active("account", 1, 20),
        "never-back": active("guest", 1),
        # First seen 6 days ago: too new for either rate, still a user.
        "new": active("account", 26),
    }

    report = summarize_returns(activity, today=today)

    overall = report["overall"]
    assert overall["users"] == 4
    assert (overall["back_week"], overall["eligible_week"]) == (1, 3)
    assert (overall["back_weeks_2_4"], overall["eligible_weeks_2_4"]) == (1, 3)
    assert overall["active_last_7_days"] == 1
    assert report["by_account_type"]["guest"]["users"] == 2
    assert report["by_week"]["2026-09-28"]["new"] == 3
    assert "back within a week     1 of 3" in format_returns(report)


def test_activity_comes_from_message_times_and_skips_merged_guests():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as session, session.begin():
            session.add_all(
                [
                    User(id="a", account_type="account", is_active=True),
                    User(id="g", account_type="guest", is_active=True, merged_into_user_id="a"),
                    Conversation(id="c", user_id="a"),
                ]
            )
            await session.flush()
            for day, role in ((1, "user"), (3, "user"), (3, "assistant")):
                session.add(
                    Message(
                        conversation_id="c",
                        user_id="a",
                        role=role,
                        content="not read",
                        created_at=datetime(2026, 10, day, 12, tzinfo=UTC),
                    )
                )
        async with sessions() as session:
            activity = await load_activity(session)
        await engine.dispose()
        return activity

    activity = asyncio.run(run())

    assert set(activity) == {"a"}
    assert activity["a"].days == {date(2026, 10, 1), date(2026, 10, 3)}
