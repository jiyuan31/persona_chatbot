"""How users rate replies: totals from the stored thumbs up/down.

Each rating keeps a copy of its reply's non-text metadata (``context``, see
feedback/repository.py), so ratings can be broken down by what the
assistant did on that turn, also after the reply itself was deleted.

    python -m backend.feedback.report
    python -m backend.feedback.report --days 7 --json report.json

Read-only. Comments are not printed; ``--comments`` adds them to the JSON.
"""

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import Message, MessageFeedback
from .schemas import FEEDBACK_REASONS


@dataclass(frozen=True)
class RatingRecord:
    rating: int
    reasons: list[str]
    context: dict[str, Any]
    comment: str | None
    created_at: datetime


def _rate(count: int, total: int) -> float:
    return round(count / total, 4) if total else 0.0


def _counts(records: list[RatingRecord]) -> dict[str, Any]:
    rated = len(records)
    helpful = sum(1 for record in records if record.rating == 1)
    return {
        "rated": rated,
        "helpful": helpful,
        "not_helpful": rated - helpful,
        "helpful_rate": _rate(helpful, rated),
    }


def _question_policy(context: dict[str, Any]) -> str:
    policy = context.get("question_policy")
    if not policy:
        return "none"
    # "blocked:venting" and "blocked:recent_question" are reported separately.
    return str(policy)


def _grounding(context: dict[str, Any]) -> str:
    if context.get("citation_count"):
        return "with_citations"
    return str(context.get("grounding") or "none")


# What each breakdown groups the ratings by.
BREAKDOWNS: dict[str, Callable[[dict[str, Any]], str]] = {
    "session_type": lambda context: str(context.get("session_type") or "unknown"),
    "gmmar_stage": lambda context: str(context.get("gmmar_stage") or "none"),
    "question_policy": _question_policy,
    "grounding": _grounding,
    "safety_level": lambda context: str(context.get("safety_level") or "none"),
    "repetition_adjusted": lambda context: (
        "unchecked" if "repetition_adjusted" not in context else str(context["repetition_adjusted"]).lower()
    ),
    "focus": lambda context: str(context.get("focus") or "self"),
    # Recorded from 2026-11-04; older ratings show as "unrecorded". A reply
    # no model wrote (safety notices, the fallback reply) has no model.
    "answered_by": lambda context: str(context.get("answered_by") or "unrecorded"),
    "prompt_version": lambda context: str(context.get("prompt_version") or "unrecorded"),
    "response_length": lambda context: str(context.get("response_length") or "unrecorded"),
    "ask_before_advice": lambda context: (
        "unrecorded" if "ask_before_advice" not in context else str(context["ask_before_advice"]).lower()
    ),
    "follow_up_frequency": lambda context: str(context.get("follow_up_frequency") or "unrecorded"),
}


def summarize(records: Iterable[RatingRecord], *, replies: int | None = None) -> dict[str, Any]:
    """Overall rates, rates per breakdown and per day, and why replies were not helpful."""
    records = sorted(records, key=lambda record: record.created_at)
    negative = [record for record in records if record.rating == -1]
    reasons = Counter(reason for record in negative for reason in record.reasons)
    by_day: dict[str, list[RatingRecord]] = {}
    for record in records:
        by_day.setdefault(record.created_at.date().isoformat(), []).append(record)

    breakdowns = {}
    for name, key in BREAKDOWNS.items():
        groups: dict[str, list[RatingRecord]] = {}
        for record in records:
            groups.setdefault(key(record.context), []).append(record)
        breakdowns[name] = {group: _counts(items) for group, items in sorted(groups.items())}

    overall = _counts(records)
    if replies is not None:
        overall["replies"] = replies
        # How many replies people bother to rate; low coverage means noisy rates.
        overall["rated_share"] = _rate(len(records), replies)
    return {
        "overall": overall,
        "reasons": {
            code: {"count": reasons[code], "share_of_not_helpful": _rate(reasons[code], len(negative))}
            for code in FEEDBACK_REASONS
        },
        "not_helpful_without_reason": sum(1 for record in negative if not record.reasons),
        "by": breakdowns,
        "by_day": {day: _counts(items) for day, items in by_day.items()},
    }


async def load_records(
    session: AsyncSession,
    *,
    since: datetime | None = None,
) -> list[RatingRecord]:
    query = select(
        MessageFeedback.rating,
        MessageFeedback.reasons,
        MessageFeedback.context,
        MessageFeedback.comment,
        MessageFeedback.created_at,
    )
    if since is not None:
        query = query.where(MessageFeedback.created_at >= since)
    records = []
    for rating, reasons, context, comment, created_at in (await session.execute(query)).all():
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        records.append(
            RatingRecord(
                rating=rating,
                reasons=list(reasons or []),
                context=dict(context or {}),
                comment=comment,
                created_at=created_at,
            )
        )
    return records


async def count_replies(session: AsyncSession, *, since: datetime | None = None) -> int:
    """Ratable replies that still exist (private sessions are deleted when they end).

    Opening greetings are left out: the interface does not offer to rate them.
    """
    query = select(Message.message_metadata).where(Message.role == "assistant")
    if since is not None:
        query = query.where(Message.created_at >= since)
    rows = (await session.execute(query)).scalars()
    return sum(1 for metadata in rows if not (metadata or {}).get("greeting"))


def format_report(report: dict[str, Any]) -> str:
    overall = report["overall"]
    if not overall["rated"]:
        return "No rated replies yet."

    def line(label: str, counts: dict[str, Any]) -> str:
        return f"  {label:<26}{counts['rated']:>7}{counts['helpful']:>9}{counts['not_helpful']:>13}{counts['helpful_rate']:>9.1%}"

    header = f"  {'':<26}{'rated':>7}{'helpful':>9}{'not helpful':>13}{'rate':>9}"
    lines = ["Reply feedback", "", header, line("all ratings", overall)]
    if "rated_share" in overall:
        lines.append(f"  {overall['rated']} of {overall['replies']} replies rated ({overall['rated_share']:.1%}).")
    lines += ["", "Why replies were not helpful (a rating can give several reasons):"]
    lines += [
        f"  {FEEDBACK_REASONS[code]:<26}{counts['count']:>6}  {counts['share_of_not_helpful']:.1%}"
        for code, counts in report["reasons"].items()
    ]
    lines.append(f"  {'(no reason given)':<26}{report['not_helpful_without_reason']:>6}")
    for name, groups in report["by"].items():
        lines += ["", f"By {name.replace('_', ' ')}:", header]
        lines += [line(group, counts) for group, counts in groups.items()]
    lines += ["", "By day:", header]
    lines += [line(day, counts) for day, counts in report["by_day"].items()]
    return "\n".join(lines)


async def run(*, days: int | None, json_path: Path | None, comments: bool = False) -> dict[str, Any]:
    from ..database.session import async_session_factory

    since = datetime.now(UTC) - timedelta(days=days) if days else None
    async with async_session_factory() as session:
        records = await load_records(session, since=since)
        replies = await count_replies(session, since=since)
    report = summarize(records, replies=replies)
    print(format_report(report))
    if json_path is not None:
        if comments:
            report["comments"] = [
                {"rating": record.rating, "reasons": record.reasons, "comment": record.comment}
                for record in records
                if record.comment
            ]
        json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Report how users rate assistant replies.")
    parser.add_argument("--days", type=int, default=None, help="only count ratings from the last N days")
    parser.add_argument("--json", type=Path, default=None, help="also save the report as JSON")
    parser.add_argument("--comments", action="store_true", help="include written comments in the JSON")
    arguments = parser.parse_args()
    asyncio.run(run(days=arguments.days, json_path=arguments.json, comments=arguments.comments))
