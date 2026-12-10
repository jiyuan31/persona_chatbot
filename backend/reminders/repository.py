from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import Reminder, ReminderDelivery
from .schedule import as_utc, local_date, local_midnight, next_occurrence

# A reminder found more than this late (the server was down) is recorded
# as missed instead of shown: no burst of stale reminders on restart.
MISSED_AFTER = timedelta(hours=2)
# An unanswered reminder is repeated once, gently, after this long...
FOLLOW_UP_AFTER = timedelta(minutes=30)
# ...and closed as missed this long after it was first shown. No more repeats.
GIVE_UP_AFTER = timedelta(hours=2)
# Per tick; the rest are claimed on the next tick.
CLAIM_BATCH = 200
MAXIMUM_REMINDERS_PER_USER = 50

# Reminders the user still sees in the list.
LISTED = ("active", "paused", "done")


def reminder_dict(row: Reminder) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "title": row.title,
        "notes": row.notes,
        "repeat": row.repeat,
        "days_of_week": list(row.days_of_week or []),
        "time_of_day": row.time_of_day,
        "start_date": local_date(row.starts_at, row.timezone),
        "timezone": row.timezone,
        "next_due_at": as_utc(row.next_due_at) if row.next_due_at else None,
        "status": row.status,
        "source": row.source,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _first_due(row: Reminder, now: datetime) -> datetime | None:
    return next_occurrence(
        repeat=row.repeat,
        days_of_week=list(row.days_of_week or []),
        time_of_day=row.time_of_day,
        starts_at=row.starts_at,
        timezone=row.timezone,
        after=now,
    )


class ReminderRepository:
    async def count_listed(self, *, session: AsyncSession, user_id: str) -> int:
        result = await session.execute(
            select(func.count())
            .select_from(Reminder)
            .where(Reminder.user_id == user_id, Reminder.status.in_(LISTED))
        )
        return int(result.scalar_one())

    async def list_for_user(self, *, session: AsyncSession, user_id: str) -> list[Reminder]:
        result = await session.execute(
            select(Reminder)
            .where(Reminder.user_id == user_id, Reminder.status.in_(LISTED))
            .order_by(Reminder.next_due_at.is_(None), Reminder.next_due_at, Reminder.created_at)
        )
        return list(result.scalars())

    async def get_check_in(self, *, session: AsyncSession, user_id: str) -> Reminder | None:
        """The user's daily check-in, on or paused. If there are several from
        before there was only one, the first in list order, which is the one
        the Reminders page switch shows."""
        result = await session.execute(
            select(Reminder)
            .where(
                Reminder.user_id == user_id,
                Reminder.kind == "check_in",
                Reminder.status.in_(("active", "paused")),
            )
            .order_by(Reminder.next_due_at.is_(None), Reminder.next_due_at, Reminder.created_at)
            .limit(1)
        )
        return result.scalars().first()

    async def get_owned(
        self, *, session: AsyncSession, user_id: str, reminder_id: UUID
    ) -> Reminder | None:
        row = await session.get(Reminder, reminder_id)
        if row is None or row.user_id != user_id or row.status == "deleted":
            return None
        return row

    async def create(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        values: dict[str, Any],
        start_date: date | None,
        source: str,
        now: datetime,
    ) -> Reminder:
        timezone = values["timezone"]
        start = start_date or local_date(now, timezone)
        row = Reminder(
            user_id=user_id,
            kind=values["kind"],
            title=values["title"],
            notes=values.get("notes"),
            repeat=values["repeat"],
            days_of_week=_days_for(values["repeat"], values.get("days_of_week") or [], start),
            time_of_day=values["time_of_day"],
            starts_at=local_midnight(start, timezone),
            timezone=timezone,
            status="active",
            source=source,
        )
        row.next_due_at = _first_due(row, now)
        session.add(row)
        await session.flush()
        await session.refresh(row)
        return row

    async def update(
        self,
        *,
        session: AsyncSession,
        row: Reminder,
        changes: dict[str, Any],
        now: datetime,
    ) -> Reminder:
        schedule_changed = False
        if row.kind == "check_in" and changes.get("kind") in (None, "check_in"):
            # The daily check-in stays a daily check-in: only its time,
            # time zone and on/off state change. (An older extra check-in can
            # still be turned into another kind, with its other changes.)
            changes = {
                field: value
                for field, value in changes.items()
                if field not in ("kind", "title", "repeat", "days_of_week")
            }
        for field in ("kind", "title", "notes"):
            if field in changes:
                setattr(row, field, changes[field])
        for field in ("repeat", "days_of_week", "time_of_day", "timezone"):
            if field in changes and changes[field] is not None:
                setattr(row, field, changes[field])
                schedule_changed = True
        if changes.get("start_date") is not None or "timezone" in changes:
            start = changes.get("start_date") or local_date(row.starts_at, row.timezone)
            row.starts_at = local_midnight(start, row.timezone)
            schedule_changed = True
        if schedule_changed or "repeat" in changes:
            row.days_of_week = _days_for(
                row.repeat, list(row.days_of_week or []), local_date(row.starts_at, row.timezone)
            )
        status = changes.get("status")
        if status is not None and status != row.status:
            row.status = status
            schedule_changed = True
        if row.status == "active" and schedule_changed:
            # Resuming or rescheduling counts from now: nothing missed while
            # paused is shown late.
            row.next_due_at = _first_due(row, now)
            await _close_open_deliveries(session, row.id)
        elif row.status != "active":
            row.next_due_at = None
            await _close_open_deliveries(session, row.id)
        row.updated_at = now
        await session.flush()
        await session.refresh(row)
        return row

    async def delete(self, *, session: AsyncSession, row: Reminder, now: datetime) -> None:
        # Kept as "deleted" so its deliveries still count in evaluation.
        row.status = "deleted"
        row.next_due_at = None
        row.updated_at = now
        await _close_open_deliveries(session, row.id)
        await session.flush()

    async def due_for_user(
        self, *, session: AsyncSession, user_id: str
    ) -> list[tuple[ReminderDelivery, Reminder]]:
        """Shown, unanswered reminders: what the reminder card displays."""
        result = await session.execute(
            select(ReminderDelivery, Reminder)
            .join(Reminder, Reminder.id == ReminderDelivery.reminder_id)
            .where(
                Reminder.user_id == user_id,
                Reminder.status.in_(("active", "done")),
                ReminderDelivery.response == "none",
                ReminderDelivery.sent_at.is_not(None),
            )
            .order_by(ReminderDelivery.due_at)
        )
        return [(delivery, reminder) for delivery, reminder in result.all()]

    async def shown_since(
        self, *, session: AsyncSession, user_id: str, since: datetime
    ):
        """Each time one of the user's reminders was due since ``since``, and
        what they did: for "Did I take my pills?" (reminders/overview.py)."""
        from .overview import Shown

        result = await session.execute(
            select(
                ReminderDelivery.reminder_id,
                ReminderDelivery.due_at,
                ReminderDelivery.response,
                ReminderDelivery.sent_at,
            )
            .join(Reminder, Reminder.id == ReminderDelivery.reminder_id)
            .where(Reminder.user_id == user_id, ReminderDelivery.due_at >= since)
        )
        return [
            Shown(reminder_id=rid, due_at=due, response=response, sent=sent is not None)
            for rid, due, response, sent in result.all()
        ]

    async def owns_delivery(
        self, *, session: AsyncSession, user_id: str, delivery_id: UUID
    ) -> bool:
        result = await session.execute(
            select(ReminderDelivery.id)
            .join(Reminder, Reminder.id == ReminderDelivery.reminder_id)
            .where(ReminderDelivery.id == delivery_id, Reminder.user_id == user_id)
        )
        return result.first() is not None

    async def respond(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        delivery_id: UUID,
        action: str,
        minutes: int,
        now: datetime,
    ) -> tuple[str, datetime | None] | None:
        """Record done / snooze / skip. None if the delivery is not the
        user's or not waiting for an answer (already answered, or missed)."""
        found = await session.execute(
            select(ReminderDelivery, Reminder)
            .join(Reminder, Reminder.id == ReminderDelivery.reminder_id)
            .where(ReminderDelivery.id == delivery_id, Reminder.user_id == user_id)
        )
        pair = found.first()
        if pair is None:
            return None
        delivery, reminder = pair
        response = {"done": "done", "snooze": "snoozed", "skip": "skipped"}[action]
        # Conditional, so a double tap or a second tab answers only once.
        claimed = await session.execute(
            update(ReminderDelivery)
            .where(
                ReminderDelivery.id == delivery.id,
                ReminderDelivery.response == "none",
                ReminderDelivery.sent_at.is_not(None),
            )
            .values(response=response, responded_at=now)
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount != 1:
            return None
        snoozed_until = None
        if action == "snooze":
            snoozed_until = now + timedelta(minutes=minutes)
            # Shown again by the dispatcher once due; the series is unchanged.
            session.add(ReminderDelivery(reminder_id=reminder.id, due_at=snoozed_until))
        await session.flush()
        await finish_one_offs(session, now)
        return response, snoozed_until


def _days_for(repeat: str, days: list[int], start: date) -> list[int]:
    if repeat != "weekly":
        return []
    return sorted(set(days)) or [start.weekday()]


async def _close_open_deliveries(session: AsyncSession, reminder_id: UUID) -> None:
    """A paused, rescheduled or deleted reminder stops showing its card."""
    await session.execute(
        update(ReminderDelivery)
        .where(ReminderDelivery.reminder_id == reminder_id, ReminderDelivery.response == "none")
        .values(response="missed", responded_at=None)
        .execution_options(synchronize_session=False)
    )


async def finish_one_offs(session: AsyncSession, now: datetime) -> None:
    """A one-off reminder that fired is done once nothing is left open
    (answered, missed, or no snooze still waiting)."""
    open_delivery = exists().where(
        ReminderDelivery.reminder_id == Reminder.id,
        ReminderDelivery.response == "none",
    )
    await session.execute(
        update(Reminder)
        .where(
            Reminder.repeat == "none",
            Reminder.status == "active",
            Reminder.next_due_at.is_(None),
            ~open_delivery,
        )
        .values(status="done", updated_at=now)
        .execution_options(synchronize_session=False)
    )


async def claim(
    session: AsyncSession,
    reminder_id: UUID,
    stored_due: datetime,
    following: datetime | None,
    now: datetime,
) -> bool:
    """Move a reminder from ``stored_due`` (the value that was read) to
    ``following``. False if it no longer has that value: someone else won."""
    advanced = await session.execute(
        update(Reminder)
        .where(
            Reminder.id == reminder_id,
            Reminder.status == "active",
            Reminder.next_due_at == stored_due,
        )
        .values(next_due_at=following, updated_at=now)
        .execution_options(synchronize_session=False)
    )
    return advanced.rowcount == 1


async def claim_due_reminders(session: AsyncSession, now: datetime) -> int:
    """Fire every active reminder whose time has come; returns how many.

    Each one is claimed with an UPDATE conditioned on the ``next_due_at``
    that was read, so with several workers (or two overlapping ticks) only
    one of them advances it and records the delivery. Works the same on
    SQLite and PostgreSQL: no row locks or SKIP LOCKED needed.
    """
    result = await session.execute(
        select(Reminder)
        .where(Reminder.status == "active", Reminder.next_due_at <= now)
        .order_by(Reminder.next_due_at)
        .limit(CLAIM_BATCH)
    )
    claimed = 0
    for row in result.scalars().all():
        stored_due = row.next_due_at
        due = as_utc(stored_due)
        # After downtime a repeating reminder skips to its next future time
        # instead of firing once for every occurrence it missed.
        following = None if row.repeat == "none" else _first_due(row, max(due, now))
        if not await claim(session, row.id, stored_due, following, now):
            continue  # Another worker claimed it, or the user changed it.
        claimed += 1
        # One card per reminder: an earlier unanswered one is closed.
        await _close_open_deliveries(session, row.id)
        late = now - due > MISSED_AFTER
        session.add(
            ReminderDelivery(
                reminder_id=row.id,
                due_at=due,
                sent_at=None if late else now,
                response="missed" if late else "none",
            )
        )
    await session.flush()
    return claimed


async def advance_deliveries(session: AsyncSession, now: datetime) -> None:
    """Show snoozed reminders whose time has come, repeat an unanswered one
    once, and close those still unanswered after that."""
    await session.execute(
        update(ReminderDelivery)
        .where(
            ReminderDelivery.response == "none",
            ReminderDelivery.sent_at.is_(None),
            ReminderDelivery.due_at < now - MISSED_AFTER,
        )
        .values(response="missed")
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        update(ReminderDelivery)
        .where(
            ReminderDelivery.response == "none",
            ReminderDelivery.sent_at.is_(None),
            ReminderDelivery.due_at <= now,
        )
        .values(sent_at=now)
        .execution_options(synchronize_session=False)
    )
    # The single follow-up.
    await session.execute(
        update(ReminderDelivery)
        .where(
            ReminderDelivery.response == "none",
            ReminderDelivery.follow_ups == 0,
            ReminderDelivery.sent_at <= now - FOLLOW_UP_AFTER,
        )
        .values(follow_ups=1)
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        update(ReminderDelivery)
        .where(
            ReminderDelivery.response == "none",
            and_(
                ReminderDelivery.follow_ups >= 1,
                ReminderDelivery.sent_at <= now - GIVE_UP_AFTER,
            ),
        )
        .values(response="missed")
        .execution_options(synchronize_session=False)
    )
    await finish_one_offs(session, now)


async def dispatch_once(session: AsyncSession, now: datetime | None = None) -> int:
    """One dispatcher tick, inside the caller's transaction."""
    now = now or datetime.now(UTC)
    claimed = await claim_due_reminders(session, now)
    await advance_deliveries(session, now)
    return claimed
