from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from .schedule import parse_time_of_day, zone

ReminderKind = Literal["appointment", "medication", "activity", "check_in", "custom"]
Repeat = Literal["none", "daily", "weekly"]

MAXIMUM_TITLE_LENGTH = 120
MAXIMUM_NOTES_LENGTH = 500
# Snooze choices the card offers are 10 minutes; the API allows a range.
MINIMUM_SNOOZE_MINUTES = 5
MAXIMUM_SNOOZE_MINUTES = 120
# There is one daily check-in per user, set by the Reminders page switch (or
# a check-in asked for in chat); it always repeats every day.
# A reminder to do the Mood check-in (frontend app/chat/check-in), which
# the reminder card opens. Named like that page's tab, so the card and
# notifications read "Reminder: Mood check-in". "Daily check-in" until
# 2026-12-08, when it opened a new chat instead (migration 20261208_35).
CHECK_IN_TITLE = "Mood check-in"


def _clean_days(days: list[int] | None) -> list[int] | None:
    if days is None:
        return None
    if any(day < 0 or day > 6 for day in days):
        raise ValueError("Days are 0 (Monday) to 6 (Sunday).")
    return sorted(set(days))


def _check_time(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        parse_time_of_day(value)
    except ValueError as exc:
        raise ValueError("Use HH:MM (24-hour) for the time.") from exc
    return value


def _check_zone(value: str | None) -> str | None:
    if value is None:
        return None
    zone(value)
    return value


class _ReminderFields(BaseModel):
    @field_validator("title", "notes", check_fields=False)
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return " ".join(value.split()) or None if value else None

    @field_validator("days_of_week", check_fields=False)
    @classmethod
    def _days(cls, days: list[int] | None) -> list[int] | None:
        return _clean_days(days)

    @field_validator("time_of_day", check_fields=False)
    @classmethod
    def _time(cls, value: str | None) -> str | None:
        return _check_time(value)

    @field_validator("timezone", check_fields=False)
    @classmethod
    def _zone(cls, value: str | None) -> str | None:
        return _check_zone(value)


class ReminderCreate(_ReminderFields):
    kind: ReminderKind = "custom"
    title: str = Field(min_length=1, max_length=MAXIMUM_TITLE_LENGTH)
    notes: str | None = Field(default=None, max_length=MAXIMUM_NOTES_LENGTH)
    repeat: Repeat = "none"
    days_of_week: list[int] = Field(default_factory=list, max_length=7)
    time_of_day: str = Field(min_length=5, max_length=5)
    # The user's local date the reminder starts on; today when omitted.
    start_date: date | None = None
    # From the browser: Intl.DateTimeFormat().resolvedOptions().timeZone.
    timezone: str = Field(min_length=1, max_length=64)
    # Confirming a reminder offered under this assistant reply (chat).
    proposal_message_id: UUID | None = None

    @model_validator(mode="after")
    def _require_title(self):
        if not self.title:
            raise ValueError("Please enter what to be reminded about.")
        if self.kind == "check_in":
            self.title = CHECK_IN_TITLE
            self.repeat = "daily"
            self.days_of_week = []
        return self


class ReminderUpdate(_ReminderFields):
    kind: ReminderKind | None = None
    title: str | None = Field(default=None, max_length=MAXIMUM_TITLE_LENGTH)
    notes: str | None = Field(default=None, max_length=MAXIMUM_NOTES_LENGTH)
    repeat: Repeat | None = None
    days_of_week: list[int] | None = Field(default=None, max_length=7)
    time_of_day: str | None = Field(default=None, min_length=5, max_length=5)
    start_date: date | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    # "done" ends a reminder; deleting is DELETE.
    status: Literal["active", "paused", "done"] | None = None

    @model_validator(mode="after")
    def _require_change(self):
        if not self.model_fields_set:
            raise ValueError("Nothing to change.")
        if "title" in self.model_fields_set and not self.title:
            raise ValueError("Please enter what to be reminded about.")
        return self


class ReminderOut(BaseModel):
    id: UUID
    kind: str
    title: str
    notes: str | None
    repeat: str
    days_of_week: list[int]
    time_of_day: str
    start_date: date
    timezone: str
    next_due_at: datetime | None
    status: str
    source: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ReminderList(BaseModel):
    reminders: list[ReminderOut]


class DueReminder(BaseModel):
    """A reminder waiting for the user's answer (the reminder card)."""

    delivery_id: UUID
    reminder_id: UUID
    kind: str
    title: str
    notes: str | None
    time_of_day: str
    due_at: datetime
    sent_at: datetime
    # The one gentle repeat of an unanswered reminder (shown, not re-announced
    # more than once).
    follow_up: bool


class DueReminderList(BaseModel):
    due: list[DueReminder]


class DeliveryResponse(BaseModel):
    action: Literal["done", "snooze", "skip"]
    minutes: int = Field(default=10, ge=MINIMUM_SNOOZE_MINUTES, le=MAXIMUM_SNOOZE_MINUTES)


class DeliveryResult(BaseModel):
    delivery_id: UUID
    response: str
    # Set when snoozed: when the reminder will be shown again.
    snoozed_until: datetime | None = None


class PushConfig(BaseModel):
    """Whether this server sends Web Push, and the key a browser subscribes with."""

    available: bool
    public_key: str | None = None


def _check_endpoint(value: str) -> str:
    # Push services are always HTTPS; anything else is not a subscription.
    if not value.startswith("https://"):
        raise ValueError("Not a push subscription endpoint.")
    return value


class PushSubscriptionKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=255)
    auth: str = Field(min_length=1, max_length=255)


class PushSubscriptionIn(BaseModel):
    """``PushSubscription.toJSON()`` from the browser."""

    endpoint: str = Field(min_length=1, max_length=2048)
    keys: PushSubscriptionKeys

    _endpoint = field_validator("endpoint")(_check_endpoint)


class PushSubscriptionRemove(BaseModel):
    endpoint: str = Field(min_length=1, max_length=2048)


class ReminderExtraction(BaseModel):
    """What the model read from "Remind me to take my pills at 8 every morning".

    Only a proposal: the backend checks it (policy.proposal_from_extraction)
    and the user must confirm it before anything is saved.
    """

    found: bool = Field(
        description="True only if the message clearly asks for a reminder with a time."
    )
    kind: ReminderKind = "custom"
    title: str = Field(
        default="",
        max_length=MAXIMUM_TITLE_LENGTH,
        description="What to be reminded of, in the user's own words, as a short phrase.",
    )
    repeat: Repeat = "none"
    days_of_week: list[int] = Field(
        default_factory=list,
        description="Weekly reminders: 0 = Monday ... 6 = Sunday.",
    )
    time_of_day: str | None = Field(default=None, description="HH:MM, 24-hour, local time.")
    start_date: str | None = Field(
        default=None, description="YYYY-MM-DD local date; null for today."
    )
