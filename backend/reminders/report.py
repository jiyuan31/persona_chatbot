"""Do reminders work? What people did when one came due, by kind.

From the stored deliveries (ReminderDelivery): each time a reminder came due
ends as done, skipped or missed; a snooze starts a new delivery, and
"none" is one still waiting for an answer. For each kind of reminder:

- done / skipped / missed, as shares of the answered or closed ones;
- done after the one gentle repeat (the repeat helped);
- snoozes;
- the done rate with a browser notification and without one;
- how many reminders were set from a chat reply and from the Reminders page.

    python -m backend.reminders.report
    python -m backend.reminders.report --days 28 --json reminders-report.json

Read-only. Titles and notes are not read: only kinds and outcomes.
"""

import argparse
import asyncio
import json
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import Reminder, ReminderDelivery

KIND_LABELS = {
    "medication": "medicine",
    "appointment": "appointment",
    "activity": "activity",
    "check_in": "daily check-in",
    "custom": "something else",
}
CLOSED = ("done", "skipped", "missed")


@dataclass(frozen=True)
class DeliveryRecord:
    kind: str
    response: str
    follow_ups: int
    pushes: int
    due_at: datetime


def _rate(count: int, total: int) -> float:
    return round(count / total, 4) if total else 0.0


def _week(moment: datetime) -> date:
    day = moment.astimezone(UTC).date()
    return day - timedelta(days=day.weekday())


def _count(records: Iterable[DeliveryRecord]) -> dict[str, Any]:
    records = list(records)
    responses = Counter(record.response for record in records)
    closed = [record for record in records if record.response in CLOSED]
    pushed = [record for record in closed if record.pushes > 0]
    not_pushed = [record for record in closed if record.pushes == 0]
    return {
        "due": len(records),
        "closed": len(closed),
        "done": responses["done"],
        "skipped": responses["skipped"],
        "missed": responses["missed"],
        "snoozed": responses["snoozed"],
        "waiting": responses["none"],
        "done_rate": _rate(responses["done"], len(closed)),
        "missed_rate": _rate(responses["missed"], len(closed)),
        "done_after_repeat": sum(1 for record in closed if record.response == "done" and record.follow_ups),
        "done_rate_with_notification": _rate(sum(1 for r in pushed if r.response == "done"), len(pushed)),
        "done_rate_without_notification": _rate(sum(1 for r in not_pushed if r.response == "done"), len(not_pushed)),
        "closed_with_notification": len(pushed),
        "closed_without_notification": len(not_pushed),
    }


def summarize(records: list[DeliveryRecord], *, set_from: Counter[str] | None = None) -> dict[str, Any]:
    by_kind: dict[str, list[DeliveryRecord]] = defaultdict(list)
    by_week: dict[date, list[DeliveryRecord]] = defaultdict(list)
    for record in records:
        by_kind[record.kind].append(record)
        by_week[_week(record.due_at)].append(record)
    return {
        "overall": _count(records),
        "by_kind": {kind: _count(by_kind[kind]) for kind in KIND_LABELS if kind in by_kind},
        "by_week": {week.isoformat(): _count(by_week[week]) for week in sorted(by_week)},
        "reminders_set_from": dict(set_from or {}),
    }


async def load_records(session: AsyncSession, *, since: datetime | None = None) -> list[DeliveryRecord]:
    query = select(
        Reminder.kind,
        ReminderDelivery.response,
        ReminderDelivery.follow_ups,
        ReminderDelivery.pushes,
        ReminderDelivery.due_at,
    ).join(Reminder, Reminder.id == ReminderDelivery.reminder_id)
    if since is not None:
        query = query.where(ReminderDelivery.due_at >= since)
    records = []
    for kind, response, follow_ups, pushes, due_at in (await session.execute(query)).all():
        if due_at.tzinfo is None:
            due_at = due_at.replace(tzinfo=UTC)
        records.append(DeliveryRecord(kind, response, follow_ups or 0, pushes or 0, due_at))
    return records


async def count_set_from(session: AsyncSession, *, since: datetime | None = None) -> Counter[str]:
    query = select(Reminder.source)
    if since is not None:
        query = query.where(Reminder.created_at >= since)
    return Counter((await session.execute(query)).scalars())


def format_report(report: dict[str, Any]) -> str:
    overall = report["overall"]
    if not overall["due"]:
        return "No reminders have come due yet."

    header = f"  {'':<16}{'due':>6}{'done':>7}{'skipped':>9}{'missed':>8}{'snoozed':>9}{'done %':>8}{'missed %':>10}"

    def line(label: str, c: dict[str, Any]) -> str:
        return (
            f"  {label:<16}{c['due']:>6}{c['done']:>7}{c['skipped']:>9}{c['missed']:>8}{c['snoozed']:>9}"
            f"{c['done_rate']:>8.1%}{c['missed_rate']:>10.1%}"
        )

    set_from = report["reminders_set_from"]
    lines = [
        "Reminders",
        "",
        "(done % and missed % are shares of the ones answered or closed; a snooze",
        " is counted, then its next showing is a new row.)",
        "",
        header,
        line("all", overall),
    ]
    lines += [line(KIND_LABELS.get(kind, kind), counts) for kind, counts in report["by_kind"].items()]
    lines += [
        "",
        f"Done after the one gentle repeat: {overall['done_after_repeat']} of {overall['done']} done.",
        f"Done with a browser notification: {overall['done_rate_with_notification']:.1%} "
        f"of {overall['closed_with_notification']}; without: {overall['done_rate_without_notification']:.1%} "
        f"of {overall['closed_without_notification']}.",
        f"Still waiting for an answer: {overall['waiting']}.",
        "",
        f"Reminders set from a chat reply: {set_from.get('chat', 0)}; "
        f"from the Reminders page: {set_from.get('settings_form', 0)}.",
        "",
        "By week due:",
        header,
    ]
    lines += [line(week, counts) for week, counts in report["by_week"].items()]
    return "\n".join(lines)


async def run(*, days: int | None, json_path: Path | None) -> dict[str, Any]:
    from ..database.session import async_session_factory

    since = datetime.now(UTC) - timedelta(days=days) if days else None
    async with async_session_factory() as session:
        records = await load_records(session, since=since)
        set_from = await count_set_from(session, since=since)
    report = summarize(records, set_from=set_from)
    print(format_report(report))
    if json_path is not None:
        json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Report what people did when their reminders came due.")
    parser.add_argument("--days", type=int, default=None, help="Only the last N days (default: all).")
    parser.add_argument("--json", type=Path, default=None, help="Also write the numbers to this JSON file.")
    arguments = parser.parse_args()
    asyncio.run(run(days=arguments.days, json_path=arguments.json))
