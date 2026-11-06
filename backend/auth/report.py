"""How people start: the Welcome screen's choices and where sign-ins happen.

Counts the SignInEvent rows (backend/auth/events.py), by week:

- Welcome shown: browsers that saw the Welcome screen (once each);
- chose guest: "Start without signing in";
- sign-ins started and finished, from the Welcome screen, from the note
  after a guest's first save ("hint"), and from the Account page;
- of those finished, returning accounts (they had signed in before) and new.

    python -m backend.auth.report
    python -m backend.auth.report --days 28 --json sign-in-report.json

Read-only, and the events say nothing about who.
"""

import argparse
import asyncio
import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import SignInEvent


@dataclass(frozen=True)
class EventRecord:
    event: str
    source: str | None
    returning_account: bool | None
    created_at: datetime


COUNTS = (
    "welcome_shown",
    "welcome_guest",
    "welcome_started",
    "welcome_finished",
    "welcome_returning",
    "welcome_new",
    "hint_started",
    "hint_finished",
    "account_started",
    "account_finished",
)


def _rate(count: int, total: int) -> float:
    return round(count / total, 4) if total else 0.0


def _week(moment: datetime) -> date:
    """The Monday of the week it falls in (UTC)."""
    day = moment.astimezone(UTC).date()
    return day - timedelta(days=day.weekday())


def _count(records: Iterable[EventRecord]) -> dict[str, Any]:
    counts = dict.fromkeys(COUNTS, 0)
    for record in records:
        if record.event == "welcome_shown":
            counts["welcome_shown"] += 1
        elif record.event == "welcome_guest":
            counts["welcome_guest"] += 1
        elif record.event in ("sign_in_started", "sign_in_completed"):
            # Flows from before sources were recorded count as Account.
            where = record.source if record.source in ("welcome", "hint") else "account"
            if record.event == "sign_in_started":
                counts[f"{where}_started"] += 1
            else:
                counts[f"{where}_finished"] += 1
                if where == "welcome":
                    counts["welcome_returning" if record.returning_account else "welcome_new"] += 1
    shown = counts["welcome_shown"]
    counts["guest_rate"] = _rate(counts["welcome_guest"], shown)
    counts["welcome_sign_in_rate"] = _rate(counts["welcome_finished"], shown)
    counts["welcome_finish_rate"] = _rate(counts["welcome_finished"], counts["welcome_started"])
    return counts


def summarize(records: list[EventRecord]) -> dict[str, Any]:
    weeks: dict[date, list[EventRecord]] = defaultdict(list)
    for record in records:
        weeks[_week(record.created_at)].append(record)
    return {
        "overall": _count(records),
        "by_week": {week.isoformat(): _count(weeks[week]) for week in sorted(weeks)},
    }


async def load_records(session: AsyncSession, *, since: datetime | None = None) -> list[EventRecord]:
    query = select(
        SignInEvent.event,
        SignInEvent.source,
        SignInEvent.returning_account,
        SignInEvent.created_at,
    )
    if since is not None:
        query = query.where(SignInEvent.created_at >= since)
    records = []
    for event, source, returning, created_at in (await session.execute(query)).all():
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        records.append(EventRecord(event, source, returning, created_at))
    return records


def format_report(report: dict[str, Any]) -> str:
    overall = report["overall"]
    if not any(overall[key] for key in COUNTS):
        return "No Welcome screen or sign-in events yet."

    header = (
        f"  {'week of':<12}{'shown':>7}{'guest':>7}{'sign-in':>9}{'done':>6}"
        f"{'returning':>11}{'new':>5}{'note':>6}{'Account':>9}"
    )

    def line(label: str, c: dict[str, Any]) -> str:
        return (
            f"  {label:<12}{c['welcome_shown']:>7}{c['welcome_guest']:>7}{c['welcome_started']:>9}"
            f"{c['welcome_finished']:>6}{c['welcome_returning']:>11}{c['welcome_new']:>5}"
            f"{c['hint_finished']:>6}{c['account_finished']:>9}"
        )

    lines = [
        "How people start",
        "",
        "Welcome screen (before setup):",
        f"  shown                    {overall['welcome_shown']}",
        f"  chose guest              {overall['welcome_guest']}  ({overall['guest_rate']:.1%} of shown)",
        f"  sign-ins started         {overall['welcome_started']}",
        f"  sign-ins finished        {overall['welcome_finished']}  ({overall['welcome_sign_in_rate']:.1%} of shown, "
        f"{overall['welcome_finish_rate']:.1%} of started)",
        f"    returning accounts     {overall['welcome_returning']}",
        f"    new accounts           {overall['welcome_new']}",
        "",
        "The note after a guest's first save:",
        f"  sign-ins started         {overall['hint_started']}",
        f"  sign-ins finished        {overall['hint_finished']}",
        "",
        "Account page (guests later, on their own):",
        f"  sign-ins started         {overall['account_started']}",
        f"  sign-ins finished        {overall['account_finished']}",
        "",
        "By week (Welcome screen, except note and Account: sign-ins finished there;",
        "sign-in = started, done = finished):",
        header,
    ]
    lines += [line(week, counts) for week, counts in report["by_week"].items()]
    return "\n".join(lines)


async def run(*, days: int | None, json_path: Path | None) -> dict[str, Any]:
    from ..database.session import async_session_factory

    since = datetime.now(UTC) - timedelta(days=days) if days else None
    async with async_session_factory() as session:
        records = await load_records(session, since=since)
    report = summarize(records)
    print(format_report(report))
    if json_path is not None:
        json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Report how people start: the Welcome screen and sign-ins.")
    parser.add_argument("--days", type=int, default=None, help="Only the last N days (default: all).")
    parser.add_argument("--json", type=Path, default=None, help="Also write the numbers to this JSON file.")
    arguments = parser.parse_args()
    asyncio.run(run(days=arguments.days, json_path=arguments.json))
