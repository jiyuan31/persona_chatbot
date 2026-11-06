"""Do people come back? Return rates and weekly use.

A user is active on a day (UTC) when they sent a message or started a game
that day. Users are grouped by their first active day:

- back within a week: active again on day 1-7 after the first;
- back in weeks 2-4: active again on day 8-30;
- each rate counts only users whose first day is long enough ago to tell
  (8 or 31 days), so new users do not pull it down;

and, by week: active users, new users, and messages per active user.
Guests and signed-in accounts are shown apart (a guest who signs in counts
as their account: their messages move with them).

    python -m backend.conversation.report
    python -m backend.conversation.report --json return-report.json

Read-only. Only times are read, never what was said. Private sessions are
deleted when they end, so their days are missing.
"""

import argparse
import asyncio
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import GameSessionRecord, Message, User

WEEK_BACK = (1, 7)
MONTH_BACK = (8, 30)


@dataclass
class UserActivity:
    account_type: str
    days: set[date] = field(default_factory=set)
    messages_by_week: dict[date, int] = field(default_factory=lambda: defaultdict(int))


def _rate(count: int, total: int) -> float:
    return round(count / total, 4) if total else 0.0


def _week(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _day(moment: datetime) -> date:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).date()


def _came_back(days: set[date], first: date, window: tuple[int, int]) -> bool:
    low, high = window
    return any(low <= (day - first).days <= high for day in days)


def _returns(users: list[UserActivity], today: date) -> dict[str, Any]:
    counts: dict[str, Any] = {"users": len(users)}
    for name, window in (("week", WEEK_BACK), ("weeks_2_4", MONTH_BACK)):
        # Only users whose first day is old enough for the whole window.
        eligible = [u for u in users if (today - min(u.days)).days > window[1]]
        back = sum(1 for u in eligible if _came_back(u.days, min(u.days), window))
        counts[f"back_{name}"] = back
        counts[f"eligible_{name}"] = len(eligible)
        counts[f"back_{name}_rate"] = _rate(back, len(eligible))
    counts["active_last_7_days"] = sum(1 for u in users if any((today - d).days < 7 for d in u.days))
    counts["average_active_days"] = round(sum(len(u.days) for u in users) / len(users), 2) if users else 0.0
    return counts


def summarize(activity: dict[str, UserActivity], *, today: date) -> dict[str, Any]:
    users = [u for u in activity.values() if u.days]
    by_type = defaultdict(list)
    for user in users:
        by_type[user.account_type].append(user)

    weeks: dict[date, dict[str, int]] = defaultdict(lambda: {"active": 0, "new": 0, "messages": 0})
    for user in users:
        first_week = _week(min(user.days))
        for week in {_week(day) for day in user.days}:
            weeks[week]["active"] += 1
        weeks[first_week]["new"] += 1
        for week, count in user.messages_by_week.items():
            weeks[week]["messages"] += count
    by_week = {
        week.isoformat(): {
            **counts,
            "messages_per_active_user": round(counts["messages"] / counts["active"], 1) if counts["active"] else 0.0,
        }
        for week, counts in sorted(weeks.items())
    }
    return {
        "overall": _returns(users, today),
        "by_account_type": {kind: _returns(group, today) for kind, group in sorted(by_type.items())},
        "by_week": by_week,
    }


async def load_activity(session: AsyncSession) -> dict[str, UserActivity]:
    kinds = dict(
        (await session.execute(select(User.id, User.account_type).where(User.merged_into_user_id.is_(None)))).all()
    )
    activity: dict[str, UserActivity] = {}

    def user(user_id: str) -> UserActivity | None:
        if user_id not in kinds:
            return None  # merged into an account, or gone
        return activity.setdefault(user_id, UserActivity(account_type=kinds[user_id]))

    messages = await session.execute(select(Message.user_id, Message.created_at).where(Message.role == "user"))
    for user_id, created_at in messages.all():
        record = user(user_id)
        if record is not None:
            day = _day(created_at)
            record.days.add(day)
            record.messages_by_week[_week(day)] += 1
    games = await session.execute(select(GameSessionRecord.user_id, GameSessionRecord.created_at))
    for user_id, created_at in games.all():
        record = user(user_id)
        if record is not None:
            record.days.add(_day(created_at))
    return activity


def format_report(report: dict[str, Any]) -> str:
    overall = report["overall"]
    if not overall["users"]:
        return "No one has sent a message or played a game yet."

    def returns(label: str, c: dict[str, Any]) -> list[str]:
        return [
            f"{label} ({c['users']} user{'' if c['users'] == 1 else 's'}, "
            f"{c['average_active_days']} active days each on average):",
            f"  back within a week     {c['back_week']} of {c['eligible_week']}  ({c['back_week_rate']:.1%})",
            f"  back in weeks 2-4      {c['back_weeks_2_4']} of {c['eligible_weeks_2_4']}  "
            f"({c['back_weeks_2_4_rate']:.1%})",
            f"  active in the last 7 days  {c['active_last_7_days']}",
        ]

    lines = ["Coming back", "", *returns("Everyone", overall)]
    names = {"guest": "Guests", "account": "Signed-in accounts"}
    for kind, counts in report["by_account_type"].items():
        lines += ["", *returns(names.get(kind, kind), counts)]
    lines += [
        "",
        "(\"of N\": users whose first day was long enough ago to tell.)",
        "",
        "By week:",
        f"  {'week of':<12}{'active':>8}{'new':>6}{'messages':>10}{'per user':>10}",
    ]
    lines += [
        f"  {week:<12}{c['active']:>8}{c['new']:>6}{c['messages']:>10}{c['messages_per_active_user']:>10}"
        for week, c in report["by_week"].items()
    ]
    return "\n".join(lines)


async def run(*, json_path: Path | None) -> dict[str, Any]:
    from ..database.session import async_session_factory

    async with async_session_factory() as session:
        activity = await load_activity(session)
    report = summarize(activity, today=datetime.now(UTC).date())
    print(format_report(report))
    if json_path is not None:
        json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Report how often people come back.")
    parser.add_argument("--json", type=Path, default=None, help="Also write the numbers to this JSON file.")
    arguments = parser.parse_args()
    asyncio.run(run(json_path=arguments.json))
