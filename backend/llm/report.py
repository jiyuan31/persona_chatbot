"""How reliable the models are: fallbacks, API key switches and speed.

From the stored ModelCall rows (backend/llm/usage.py), for each task (the
safety check, the turn analysis, the reply, memory, summaries, ...):

- answered at all, and by the task's first route;
- answered by the same model on another API key ("key switch", a 429), or
  by another model ("model switch", an overload or timeout);
- not answered: failed (no model in time), rejected, invalid output;
- how long it took (median and the slowest 5%: p95), answered ones only;
- the first error seen (429 quota, 503 overload, 504 timeout).

    python -m backend.llm.report
    python -m backend.llm.report --days 7 --json model-report.json

Read-only. The rows hold no prompt, reply or user.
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

from ..database.models import ModelCall


@dataclass(frozen=True)
class CallRecord:
    task: str
    outcome: str
    provider: str | None
    model: str | None
    first_route: bool
    key_switch: bool
    model_switch: bool
    error_code: int | None
    latency_ms: int
    created_at: datetime


def _rate(count: int, total: int) -> float:
    return round(count / total, 4) if total else 0.0


def _percentile(values: list[int], share: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def _count(records: Iterable[CallRecord]) -> dict[str, Any]:
    records = list(records)
    outcomes = Counter(record.outcome for record in records)
    answered = [record for record in records if record.outcome == "ok"]
    latencies = [record.latency_ms for record in answered]
    return {
        "calls": len(records),
        "answered": len(answered),
        "answered_rate": _rate(len(answered), len(records)),
        "first_route": sum(1 for r in answered if r.first_route),
        "first_route_rate": _rate(sum(1 for r in answered if r.first_route), len(answered)),
        "key_switch": sum(1 for r in answered if r.key_switch),
        "model_switch": sum(1 for r in answered if r.model_switch),
        "failed": outcomes["failed"],
        "rejected": outcomes["rejected"],
        "invalid_output": outcomes["invalid_output"],
        "cancelled": outcomes["cancelled"],
        "median_ms": _percentile(latencies, 0.5),
        "p95_ms": _percentile(latencies, 0.95),
        "first_errors": {
            str(code): count
            for code, count in Counter(r.error_code for r in records if r.error_code is not None).most_common()
        },
    }


def summarize(records: list[CallRecord]) -> dict[str, Any]:
    by_task: dict[str, list[CallRecord]] = defaultdict(list)
    by_model: dict[str, list[CallRecord]] = defaultdict(list)
    by_day: dict[date, list[CallRecord]] = defaultdict(list)
    for record in records:
        by_task[record.task].append(record)
        if record.outcome == "ok":
            by_model[f"{record.model} ({record.provider})"].append(record)
        by_day[record.created_at.astimezone(UTC).date()].append(record)
    return {
        "overall": _count(records),
        "by_task": {task: _count(group) for task, group in sorted(by_task.items())},
        "answered_by": {name: _count(group) for name, group in sorted(by_model.items())},
        "by_day": {day.isoformat(): _count(by_day[day]) for day in sorted(by_day)},
    }


async def load_records(session: AsyncSession, *, since: datetime | None = None) -> list[CallRecord]:
    query = select(
        ModelCall.task,
        ModelCall.outcome,
        ModelCall.provider,
        ModelCall.model,
        ModelCall.first_route,
        ModelCall.key_switch,
        ModelCall.model_switch,
        ModelCall.error_code,
        ModelCall.latency_ms,
        ModelCall.created_at,
    )
    if since is not None:
        query = query.where(ModelCall.created_at >= since)
    records = []
    for row in (await session.execute(query)).all():
        created_at = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=UTC)
        records.append(
            CallRecord(
                row.task, row.outcome, row.provider, row.model, row.first_route,
                row.key_switch, row.model_switch, row.error_code, row.latency_ms, created_at,
            )
        )
    return records


def format_report(report: dict[str, Any]) -> str:
    overall = report["overall"]
    if not overall["calls"]:
        return "No model calls recorded yet."

    header = (
        f"  {'':<24}{'calls':>7}{'answered':>10}{'1st route':>11}{'key sw.':>9}{'model sw.':>11}"
        f"{'failed':>8}{'median':>9}{'p95':>8}"
    )

    def line(label: str, c: dict[str, Any]) -> str:
        return (
            f"  {label:<24}{c['calls']:>7}{c['answered_rate']:>10.1%}{c['first_route_rate']:>11.1%}"
            f"{c['key_switch']:>9}{c['model_switch']:>11}{c['failed'] + c['rejected'] + c['invalid_output']:>8}"
            f"{c['median_ms']:>7}ms{c['p95_ms']:>6}ms"
        )

    errors = ", ".join(f"{code}: {count}" for code, count in overall["first_errors"].items()) or "none"
    lines = [
        "Model reliability",
        "",
        "(1st route: share of answered ones answered by the task's first model and key.",
        " key sw.: same model, another API key. model sw.: another model.",
        " failed: not answered (no model in time, rejected or invalid output).",
        " median and p95: time to answer, answered ones only.)",
        "",
        header,
        line("all", overall),
    ]
    lines += [line(task, counts) for task, counts in report["by_task"].items()]
    lines += ["", f"First errors seen: {errors}.", "", "Answered by:"]
    lines += [f"  {name:<44}{counts['calls']:>7}" for name, counts in report["answered_by"].items()]
    lines += ["", "By day:", header]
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
    parser = argparse.ArgumentParser(description="Report how reliable and fast the models are.")
    parser.add_argument("--days", type=int, default=None, help="Only the last N days (default: all).")
    parser.add_argument("--json", type=Path, default=None, help="Also write the numbers to this JSON file.")
    arguments = parser.parse_args()
    asyncio.run(run(days=arguments.days, json_path=arguments.json))
