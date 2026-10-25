"""How often replies repeat: totals from the stored assistant-message metadata.

Every reply that went through the repetition check stores
``repetition_adjustments`` (see gmmar/repetition.py): ``[]`` when it was
fresh, otherwise what the first draft repeated, plus ``"unresolved"`` when
the one retry did not fix it. Replies without the key were never checked
(safety, pause and game replies, and messages saved before the check
existed), so they are left out of every rate.

    python -m backend.gmmar.repetition_report
    python -m backend.gmmar.repetition_report --days 7 --json report.json

Read-only. Private sessions are deleted when they end, so their replies are
only counted while they still exist.
"""

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import Conversation, Message
from .repetition import (
    REPEATED_OPENING,
    REPEATED_SENTENCE,
    REPEATED_SUGGESTION,
    UNRESOLVED,
)

PROBLEMS = (REPEATED_OPENING, REPEATED_SENTENCE, REPEATED_SUGGESTION)


@dataclass(frozen=True)
class ReplyRecord:
    adjustments: list[str]
    session_type: str
    created_at: datetime


def _rate(count: int, total: int) -> float:
    return round(count / total, 4) if total else 0.0


def _counts(records: list[ReplyRecord]) -> dict[str, Any]:
    checked = len(records)
    repeated = sum(1 for record in records if record.adjustments)
    unresolved = sum(1 for record in records if UNRESOLVED in record.adjustments)
    problems = Counter(problem for record in records for problem in record.adjustments if problem in PROBLEMS)
    return {
        "checked": checked,
        "repeated": repeated,
        # Share of checked replies whose first draft repeated something.
        "repetition_rate": _rate(repeated, checked),
        # Repeats the one retry fixed, and those still sent with a repeat.
        "fixed_by_retry": repeated - unresolved,
        "unresolved": unresolved,
        # Share of checked replies the user actually received with a repeat.
        "sent_with_repetition_rate": _rate(unresolved, checked),
        # An extra model call was made for every repeated first draft.
        "extra_model_calls": repeated,
        "by_problem": {
            problem: {"count": problems[problem], "rate": _rate(problems[problem], checked)}
            for problem in PROBLEMS
        },
    }


def summarize(records: Iterable[ReplyRecord]) -> dict[str, Any]:
    """Overall, per-session-type and per-day repetition frequency."""
    records = sorted(records, key=lambda record: record.created_at)
    by_type: dict[str, list[ReplyRecord]] = {}
    by_day: dict[str, list[ReplyRecord]] = {}
    for record in records:
        by_type.setdefault(record.session_type, []).append(record)
        by_day.setdefault(record.created_at.date().isoformat(), []).append(record)
    return {
        "overall": _counts(records),
        "by_session_type": {name: _counts(items) for name, items in sorted(by_type.items())},
        "by_day": {day: _counts(items) for day, items in by_day.items()},
    }


async def load_records(
    session: AsyncSession,
    *,
    since: datetime | None = None,
) -> list[ReplyRecord]:
    """Assistant replies that went through the repetition check."""
    query = (
        select(Message.message_metadata, Conversation.session_type, Message.created_at)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.role == "assistant")
    )
    if since is not None:
        query = query.where(Message.created_at >= since)
    rows = (await session.execute(query)).all()

    records = []
    for metadata, session_type, created_at in rows:
        adjustments = (metadata or {}).get("repetition_adjustments")
        if not isinstance(adjustments, list):
            continue
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        records.append(ReplyRecord(adjustments=adjustments, session_type=session_type, created_at=created_at))
    return records


def format_report(report: dict[str, Any]) -> str:
    overall = report["overall"]
    if not overall["checked"]:
        return "No checked replies yet (replies saved before the repetition check are not counted)."

    def line(label: str, counts: dict[str, Any]) -> str:
        return (
            f"{label:<14}{counts['checked']:>8}{counts['repeated']:>10}"
            f"{counts['repetition_rate']:>9.1%}{counts['unresolved']:>12}{counts['sent_with_repetition_rate']:>9.1%}"
        )

    header = f"{'':<14}{'checked':>8}{'repeated':>10}{'rate':>9}{'unresolved':>12}{'sent':>9}"
    lines = ["Repetition frequency", "", header, line("all replies", overall)]
    lines += [line(name, counts) for name, counts in report["by_session_type"].items()]
    lines += ["", "By problem (share of checked replies):"]
    lines += [
        f"  {problem:<22}{counts['count']:>6}  {counts['rate']:.1%}"
        for problem, counts in overall["by_problem"].items()
    ]
    lines += [
        "",
        f"Fixed by the retry: {overall['fixed_by_retry']} of {overall['repeated']}; "
        f"extra model calls: {overall['extra_model_calls']}.",
        "",
        "By day:",
    ]
    lines += [line(day, counts) for day, counts in report["by_day"].items()]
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
    parser = argparse.ArgumentParser(description="Report how often assistant replies repeat earlier replies.")
    parser.add_argument("--days", type=int, default=None, help="only count replies from the last N days")
    parser.add_argument("--json", type=Path, default=None, help="also save the report as JSON")
    arguments = parser.parse_args()
    asyncio.run(run(days=arguments.days, json_path=arguments.json))
