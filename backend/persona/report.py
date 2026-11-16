"""Which setup answers people choose, and whether they keep them.

Almost every setup question starts with an answer chosen, and most people
keep it, so "the most chosen option" mostly measures the default. This
report says, for each question, how many kept the preselected answer, what
the others chose instead, and how many changed it later in Settings.

    python -m backend.persona.report
    python -m backend.persona.report --since 2026-11-01 --json setup.json

Read-only, counts only. From the stored answers, nothing new is tracked:

* Your assistant: the first saved version (user_persona_versions) is the
  setup answer; any later version that differs is a change in Settings.
* Picture: the first saved picture (user_avatar_versions), and whether the
  name it suggests was kept.
* About you: only the current answers exist (no history), so these say
  what people have now, not what they chose at setup.

Left out, so no answer can point to one person in a small study: written
answers (names, city, the other country) and the questions marked
sensitive (about the person someone cares for). Counts from 1 to
``min_count - 1`` are shown as "<5", and where one hidden count could be
worked out from the others, the largest is shown as a range instead.
Counts in different tables can still sometimes be combined, so the report
is for the study team only, not for sharing.
"""

import argparse
import asyncio
import json
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..avatar.catalog import AVATAR_CATALOG_BY_ID
from ..database.models import UserAvatar, UserAvatarVersion, UserPersona, UserPersonaVersion, UserProfile
from ..user_profile.definition import USER_PROFILE_FIELDS
from .definition import PERSONA_FIELDS

MIN_COUNT = 5

# When a default changed, and what it was before: the answer someone "kept"
# is the one preselected when they did setup. Response length moved from
# Short to Balanced at 22:55 UTC on 2026-11-15 (definition.py saved then).
DEFAULT_CHANGES: dict[str, list[tuple[datetime, Any]]] = {
    "response_length": [(datetime(2026, 11, 15, 22, 55, tzinfo=UTC), "short")],
}

NO_PICTURE = "none"

# The assistant questions with options (the name is reported with the picture).
PERSONA_CHOICES = [field for field in PERSONA_FIELDS if field.options]
# About you: questions with options that setup asks, minus the sensitive ones
# and the long country list (a single country could point to one person).
PROFILE_CHOICES = [
    field
    for field in USER_PROFILE_FIELDS
    if field.options and field.include_in_onboarding and not field.sensitive and not field.long_list
]


@dataclass(frozen=True)
class PersonaHistory:
    """One person's assistant settings: every saved version, oldest first."""

    versions: list[tuple[datetime, dict[str, Any]]]

    @property
    def setup_at(self) -> datetime:
        return self.versions[0][0]

    @property
    def setup(self) -> dict[str, Any]:
        return self.versions[0][1]

    @property
    def current(self) -> dict[str, Any]:
        return self.versions[-1][1]


@dataclass(frozen=True)
class SetupRecord:
    persona: PersonaHistory
    # The first picture chosen: a catalog id, NO_PICTURE, or None (not recorded).
    picture: str | None
    profile: dict[str, Any] | None


def default_shown(key: str, at: datetime, current_default: Any) -> Any:
    """The answer preselected for ``key`` when setup was done at ``at``."""
    for changed_at, earlier in sorted(DEFAULT_CHANGES.get(key, [])):
        if at < changed_at:
            return earlier
    return current_default


def _hide(counts: dict[str, int], min_count: int, *, complementary: bool) -> dict[str, int | str | None]:
    """Counts with small ones hidden (None).

    ``complementary``: the counts add up to the number of people, so one
    hidden count could be worked out from the others (52 people, 49 kept:
    3 changed). The largest count is then shown as a range ("48–51"),
    which says no more about the hidden one than "<5" does. Hiding the 49
    as well, as before, left the table saying nothing."""
    shown: dict[str, int | str | None] = {
        key: (None if 0 < count < min_count else count) for key, count in counts.items()
    }
    hidden = [key for key, value in shown.items() if value is None]
    if complementary and len(hidden) == 1:
        others = [key for key, value in shown.items() if value]
        if others:
            widest = max(others, key=lambda key: counts[key])
            # Everything but the hidden count and this one is shown exactly.
            rest = sum(counts.values()) - sum(counts[key] for key in others if key != widest)
            shown[widest] = f"{max(rest - (min_count - 1), 0)}–{rest - 1}"
    return shown


def _label(field: Any, value: Any) -> str:
    for option in field.options:
        if option.value == value:
            return option.label
    return "(not answered)" if value in (None, "", []) else "(other)"


def _choice_counts(field: Any, values: Iterable[Any]) -> dict[str, int]:
    """Count per option label, every option listed (0 if nobody chose it)."""
    counts = Counter({option.label: 0 for option in field.options})
    for value in values:
        if value == []:
            counts["(nothing ticked)"] += 1
        for item in value if isinstance(value, list) else [value]:
            counts[_label(field, item)] += 1
    return dict(counts)


def _pad(label: str, width: int) -> str:
    """``label`` padded to ``width`` columns; Chinese characters take two."""
    columns = sum(2 if unicodedata.east_asian_width(char) in "WF" else 1 for char in label)
    return label + " " * max(width - columns, 0)


def summarize(records: Iterable[SetupRecord], *, min_count: int = MIN_COUNT) -> dict[str, Any]:
    records = list(records)
    people = len(records)
    report: dict[str, Any] = {"people": people, "min_count": min_count, "assistant": {}, "about_you": {}}

    for field in PERSONA_CHOICES:
        kept = changed_later = 0
        setup_values, current_values = [], []
        for record in records:
            setup_value = record.persona.setup.get(field.key, field.default)
            setup_values.append(setup_value)
            current_values.append(record.persona.current.get(field.key, setup_value))
            if setup_value == default_shown(field.key, record.persona.setup_at, field.default):
                kept += 1
            if any(values.get(field.key, setup_value) != setup_value for _, values in record.persona.versions[1:]):
                changed_later += 1
        report["assistant"][field.key] = {
            "question": field.question,
            "default_now": _label(field, field.default),
            "kept_default": _hide({"kept": kept, "changed": people - kept}, min_count, complementary=True),
            "at_setup": _hide(_choice_counts(field, setup_values), min_count, complementary=True),
            "changed_later_in_settings": _hide(
                {"changed": changed_later, "not_changed": people - changed_later}, min_count, complementary=True
            ),
            "now": _hide(_choice_counts(field, current_values), min_count, complementary=True),
        }

    # Pictures, and whether the name a picture suggests was kept.
    pictures = Counter({avatar.label: 0 for avatar in AVATAR_CATALOG_BY_ID.values() if avatar.enabled})
    pictures["No picture"] = 0
    names = Counter({"kept_picture_name": 0, "typed_own_name": 0, "no_picture": 0, "not_recorded": 0})
    for record in records:
        if record.picture is None:
            pictures["(not recorded)"] += 1
            names["not_recorded"] += 1
        elif record.picture == NO_PICTURE:
            pictures["No picture"] += 1
            names["no_picture"] += 1
        else:
            avatar = AVATAR_CATALOG_BY_ID.get(record.picture)
            pictures[avatar.label if avatar else "(retired picture)"] += 1
            suggested = (avatar.persona_defaults.get("display_name") if avatar else None) or ""
            setup_name = str(record.persona.setup.get("display_name") or "")
            same = suggested and setup_name.strip().casefold() == suggested.casefold()
            names["kept_picture_name" if same else "typed_own_name"] += 1
    report["picture"] = {
        "at_setup": _hide(dict(pictures), min_count, complementary=True),
        "name": _hide(dict(names), min_count, complementary=True),
    }

    profiles = [record.profile for record in records if record.profile is not None]
    report["about_you_people"] = len(profiles)
    for field in PROFILE_CHOICES:
        # Only people the question was shown to (none are conditional today).
        asked = [profile for profile in profiles if field.is_shown(profile)]
        values = [profile.get(field.key, field.default) for profile in asked]
        same = sum(1 for value in values if value == field.default)
        report["about_you"][field.key] = {
            "question": field.question,
            "default_now": (
                ", ".join(_label(field, item) for item in field.default)
                if isinstance(field.default, list)
                else _label(field, field.default)
            ),
            "asked": len(asked),
            "same_as_default": _hide(
                {"same": same, "different": len(asked) - same}, min_count, complementary=True
            ),
            # A multiple-choice question's counts do not add up to the total.
            "now": _hide(
                _choice_counts(field, values), min_count, complementary=field.field_type != "multiple_choice"
            ),
        }
    return report


def _cell(value: int | str | None, total: int, min_count: int) -> str:
    if value is None:
        return f"{'<' + str(min_count):>6}"
    if isinstance(value, str):  # a range standing in for an exact count
        return f"{value:>6}"
    share = f"{value / total:.0%}" if total else "-"
    return f"{value:>6}  {share:>5}"


def format_report(report: dict[str, Any]) -> str:
    people = report["people"]
    min_count = report["min_count"]
    if not people:
        return "Nobody has finished setup yet."
    lines = [
        f"Setup answers: {people} people finished setup.",
        f"Counts under {min_count} show as <{min_count}.",
    ]

    def table(title: str, counts: dict[str, int | None], total: int) -> None:
        lines.append(f"  {title}")
        lines.extend(f"    {_pad(label, 32)}{_cell(value, total, min_count)}" for label, value in counts.items())

    lines += ["", "YOUR ASSISTANT (setup answers, then changes in Settings)"]
    for item in report["assistant"].values():
        lines += ["", f"{item['question']}  (preselected now: {item['default_now']})"]
        table("Kept the preselected answer:", item["kept_default"], people)
        table("Chosen at setup:", item["at_setup"], people)
        table("Changed later in Settings:", item["changed_later_in_settings"], people)
        table("Now:", item["now"], people)

    lines += ["", "PICTURE"]
    table("Chosen at setup:", report["picture"]["at_setup"], people)
    table("The assistant's name:", report["picture"]["name"], people)

    lines += ["", f"ABOUT YOU (current answers only; {report['about_you_people']} people)"]
    for item in report["about_you"].values():
        lines += ["", f"{item['question']}  (preselected now: {item['default_now']})"]
        table("Same as the preselected answer:", item["same_as_default"], item["asked"])
        table("Now:", item["now"], item["asked"])
    return "\n".join(lines)


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


async def load_records(session: AsyncSession, *, since: datetime | None = None) -> list[SetupRecord]:
    personas = (
        await session.execute(
            select(UserPersona.id, UserPersona.user_id, UserPersona.values, UserPersona.created_at).where(
                UserPersona.onboarding_completed.is_(True)
            )
        )
    ).all()
    versions: dict[Any, list[tuple[datetime, dict[str, Any]]]] = {}
    for persona_id, created_at, values in (
        await session.execute(
            select(UserPersonaVersion.persona_id, UserPersonaVersion.created_at, UserPersonaVersion.values).order_by(
                UserPersonaVersion.persona_id, UserPersonaVersion.version
            )
        )
    ).all():
        versions.setdefault(persona_id, []).append((_utc(created_at), dict(values or {})))

    first_pictures: dict[str, str] = {}
    for user_id, source, configuration in (
        await session.execute(
            select(UserAvatar.user_id, UserAvatarVersion.source, UserAvatarVersion.configuration)
            .join(UserAvatarVersion, UserAvatarVersion.avatar_id == UserAvatar.id)
            .order_by(UserAvatar.user_id, UserAvatarVersion.version)
        )
    ).all():
        if user_id not in first_pictures:
            catalog_id = (configuration or {}).get("catalog_avatar_id")
            first_pictures[user_id] = NO_PICTURE if source == "none" else str(catalog_id or "(other)")

    profiles = {
        user_id: dict(values or {})
        for user_id, values in (
            await session.execute(
                select(UserProfile.user_id, UserProfile.values).where(UserProfile.onboarding_completed.is_(True))
            )
        ).all()
    }

    records = []
    for persona_id, user_id, values, created_at in personas:
        # Saved before versions were kept: the current values stand in for setup.
        history = PersonaHistory(versions.get(persona_id) or [(_utc(created_at), dict(values or {}))])
        if since is not None and history.setup_at < since:
            continue
        records.append(SetupRecord(persona=history, picture=first_pictures.get(user_id), profile=profiles.get(user_id)))
    return records


async def run(*, since: date | None, json_path: Path | None, min_count: int) -> dict[str, Any]:
    from ..database.session import async_session_factory

    start = datetime(since.year, since.month, since.day, tzinfo=UTC) if since else None
    async with async_session_factory() as session:
        records = await load_records(session, since=start)
    report = summarize(records, min_count=min_count)
    print(format_report(report))
    if json_path is not None:
        json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Report which setup answers people choose and keep.")
    parser.add_argument("--since", type=date.fromisoformat, default=None, help="only people who did setup on or after YYYY-MM-DD")
    parser.add_argument("--json", type=Path, default=None, help="also save the report as JSON")
    parser.add_argument("--min-count", type=int, default=MIN_COUNT, help=f"hide counts below this (default {MIN_COUNT})")
    arguments = parser.parse_args()
    asyncio.run(run(since=arguments.since, json_path=arguments.json, min_count=arguments.min_count))
