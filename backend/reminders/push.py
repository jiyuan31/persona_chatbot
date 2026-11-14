"""Web Push for reminders: a due reminder reaches the phone while the app is
closed (the in-app card still shows it once the app is open).

Each delivery is pushed at most twice: when it is shown and for its single
follow-up, the same once-plus-one rule as the card. ``ReminderDelivery.pushes``
records what was already considered, claimed with a conditional UPDATE like
the dispatcher's own claims, so several workers never push twice. A user in
a private session gets no push at all: the card is there when they look.
"""

import asyncio
import json
import logging
import os
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable

import requests
from pywebpush import WebPushException, webpush

try:
    # The push library's own rule for VAPID_SUBJECT, so the two cannot disagree.
    from py_vapid import _check_sub as _library_accepts_subject
except ImportError:  # pragma: no cover - a py_vapid without it
    _library_accepts_subject = None
from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import Conversation, PushSubscription, Reminder, ReminderDelivery
from .repository import FOLLOW_UP_AFTER

logger = logging.getLogger(__name__)

# A private conversation with a message this recent means the user is in a
# private session now.
PRIVATE_SESSION_ACTIVE = timedelta(minutes=30)
# Most devices one user keeps notifications on; the oldest is dropped.
MAXIMUM_SUBSCRIPTIONS_PER_USER = 10
# A push not delivered by then (phone off) is dropped: the follow-up, or the
# card, takes over.
PUSH_TTL_SECONDS = int(FOLLOW_UP_AFTER.total_seconds())
SEND_TIMEOUT_SECONDS = 10
# The push service says the subscription no longer exists.
GONE = (404, 410)


@dataclass(frozen=True)
class VapidConfig:
    public_key: str
    private_key: str
    subject: str


# Subjects already reported as unusable, so the minute-by-minute dispatcher
# logs each one once rather than every tick.
_reported_subjects: set[str] = set()


def subject_is_valid(subject: str) -> bool:
    """Whether the push library will sign with this VAPID_SUBJECT: a mailto:
    address, or an https:// address with no port or path. It raises when
    signing on anything else, so a bad value is caught here instead."""
    if _library_accepts_subject is not None:
        return _library_accepts_subject(subject)
    return re.match(r"^(mailto:[^@\s]+@[\w.-]+|https://[\w-]+(\.[\w-]+)+)$", subject, re.I) is not None


def vapid_config() -> VapidConfig | None:
    """VAPID keys from the environment, or None: push is then off and
    reminders show only in the app. A subject the push library would refuse
    also turns push off, with an error in the log."""
    public_key = os.getenv("VAPID_PUBLIC_KEY", "").strip()
    private_key = os.getenv("VAPID_PRIVATE_KEY", "").strip()
    subject = os.getenv("VAPID_SUBJECT", "").strip()
    if not (public_key and private_key and subject):
        return None
    if not subject_is_valid(subject):
        if subject not in _reported_subjects:
            _reported_subjects.add(subject)
            logger.error(
                "Push reminders are off: VAPID_SUBJECT %r is not accepted by the push "
                "library. Use mailto:you@example.org, or an https:// address with no "
                "port (such as https://example.org). Reminders still show in the app.",
                subject,
            )
        return None
    return VapidConfig(public_key=public_key, private_key=private_key, subject=subject)


def log_push_status() -> None:
    """One line at startup saying whether reminders are pushed."""
    if vapid_config() is not None:
        logger.info("Push reminders are on.")
    elif not os.getenv("VAPID_PUBLIC_KEY", "").strip():
        logger.info("Push reminders are off (no VAPID keys); reminders show in the app.")
    # A bad subject has already been logged as an error by vapid_config().


@dataclass(frozen=True)
class Push:
    endpoint: str
    p256dh: str
    auth: str
    payload: dict[str, Any]


def reminder_payload(*, delivery_id: str, title: str, follow_up: bool) -> dict[str, Any]:
    """What public/sw.js shows. Only the user's own words, as on the card;
    never the reminder's notes."""
    return {
        "title": "Just checking in" if follow_up else "Reminder",
        "body": title,
        # Same tag: the follow-up replaces the first notification.
        "tag": delivery_id,
        "url": "/chat",
    }


async def save_subscription(
    session: AsyncSession, *, user_id: str, endpoint: str, p256dh: str, auth: str
) -> None:
    """Add or refresh this browser's subscription. An endpoint saved for
    another user (the device signed in to another account) moves here."""
    found = await session.execute(
        select(PushSubscription).where(PushSubscription.endpoint == endpoint)
    )
    row = found.scalars().first()
    if row is not None:
        row.user_id, row.p256dh, row.auth = user_id, p256dh, auth
        await session.flush()
        return
    owned = await session.execute(
        select(PushSubscription.id)
        .where(PushSubscription.user_id == user_id)
        .order_by(PushSubscription.created_at.desc(), PushSubscription.id)
        .offset(MAXIMUM_SUBSCRIPTIONS_PER_USER - 1)
    )
    stale = [subscription_id for (subscription_id,) in owned.all()]
    if stale:
        await session.execute(delete(PushSubscription).where(PushSubscription.id.in_(stale)))
    session.add(PushSubscription(user_id=user_id, endpoint=endpoint, p256dh=p256dh, auth=auth))
    await session.flush()


async def delete_subscription(session: AsyncSession, *, user_id: str, endpoint: str) -> None:
    await session.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user_id, PushSubscription.endpoint == endpoint
        )
    )


async def users_in_private_session(
    session: AsyncSession, user_ids: set[str], now: datetime
) -> set[str]:
    result = await session.execute(
        select(Conversation.user_id)
        .where(
            Conversation.user_id.in_(user_ids),
            Conversation.privacy_mode == "ephemeral",
            Conversation.status != "deleted",
            Conversation.last_message_at >= now - PRIVATE_SESSION_ACTIVE,
            or_(Conversation.expires_at.is_(None), Conversation.expires_at >= now),
        )
        .distinct()
    )
    return set(result.scalars())


async def claim_pushes(session: AsyncSession, now: datetime) -> list[Push]:
    """Pushes owed for reminders shown (or followed up) since the last tick,
    inside the dispatcher's transaction. Each delivery is marked whether or
    not a push is sent (no subscription, private session), so nothing is
    pushed late."""
    result = await session.execute(
        select(ReminderDelivery, Reminder)
        .join(Reminder, Reminder.id == ReminderDelivery.reminder_id)
        .where(
            Reminder.status.in_(("active", "done")),
            ReminderDelivery.response == "none",
            ReminderDelivery.sent_at.is_not(None),
            ReminderDelivery.pushes < ReminderDelivery.follow_ups + 1,
        )
    )
    owed: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for delivery, reminder in result.all():
        # Conditional, so another worker that already claimed it wins.
        claimed = await session.execute(
            update(ReminderDelivery)
            .where(ReminderDelivery.id == delivery.id, ReminderDelivery.pushes == delivery.pushes)
            .values(pushes=delivery.follow_ups + 1)
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount != 1:
            continue
        owed[reminder.user_id].append(
            reminder_payload(
                delivery_id=str(delivery.id),
                title=reminder.title,
                follow_up=delivery.follow_ups > 0,
            )
        )
    if not owed:
        return []
    for user_id in await users_in_private_session(session, set(owed), now):
        del owed[user_id]
    if not owed:
        return []
    subscriptions = await session.execute(
        select(PushSubscription).where(PushSubscription.user_id.in_(set(owed)))
    )
    return [
        Push(endpoint=row.endpoint, p256dh=row.p256dh, auth=row.auth, payload=payload)
        for row in subscriptions.scalars()
        for payload in owed[row.user_id]
    ]


def send_push(push: Push, config: VapidConfig) -> int | None:
    """Send one push (blocking). None when it was accepted, else the push
    service's status code (0 if it could not be reached)."""
    try:
        webpush(
            subscription_info={
                "endpoint": push.endpoint,
                "keys": {"p256dh": push.p256dh, "auth": push.auth},
            },
            data=json.dumps(push.payload),
            vapid_private_key=config.private_key,
            vapid_claims={"sub": config.subject},
            ttl=PUSH_TTL_SECONDS,
            # Delivered promptly even when the phone is idle.
            headers={"Urgency": "high"},
            timeout=SEND_TIMEOUT_SECONDS,
        )
    except WebPushException as exc:
        return exc.response.status_code if exc.response is not None else 0
    except requests.RequestException:
        return 0
    except Exception as exc:
        # Anything else (a key or claim the library refuses, say) fails this
        # push only, never the other pushes or the dispatcher. The type only:
        # a message could include the endpoint.
        logger.error("A reminder push could not be sent (%s).", type(exc).__name__)
        return 0
    return None


async def send_pushes(
    pushes: list[Push],
    config: VapidConfig,
    session_factory: Callable[[], AsyncSession],
) -> int:
    """Send after the dispatcher's transaction is committed; returns how many
    were accepted. Subscriptions the push service has dropped are deleted."""
    sent = 0
    gone: set[str] = set()
    for push in pushes:
        status = await asyncio.to_thread(send_push, push, config)
        if status is None:
            sent += 1
        elif status in GONE:
            gone.add(push.endpoint)
        else:
            # Never log the endpoint or the payload.
            logger.warning("A reminder push failed (status %s).", status)
    if gone:
        async with session_factory() as session, session.begin():
            await session.execute(
                delete(PushSubscription).where(PushSubscription.endpoint.in_(gone))
            )
    return sent
