from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ..conversation.repository import ConversationRepository
from ..database.models import Message
from ..database.session import get_db_session
from ..dependencies import get_current_user_id
from .models import (
    DeliveryResponse,
    DeliveryResult,
    DueReminder,
    DueReminderList,
    PushConfig,
    PushSubscriptionIn,
    PushSubscriptionRemove,
    ReminderCreate,
    ReminderList,
    ReminderOut,
    ReminderUpdate,
)
from .push import delete_subscription, save_subscription, vapid_config
from .repository import MAXIMUM_REMINDERS_PER_USER, ReminderRepository, reminder_dict
from .schedule import as_utc

router = APIRouter(tags=["reminders"])
repository = ReminderRepository()
conversations = ConversationRepository()

NOT_FOUND = {"code": "REMINDER_NOT_FOUND", "message": "That reminder was not found."}
PROPOSAL_NOT_FOUND = {
    "code": "REMINDER_PROPOSAL_NOT_FOUND",
    "message": "That reminder suggestion was not found.",
}
PROPOSAL_ANSWERED = {
    "code": "REMINDER_PROPOSAL_ANSWERED",
    "message": "That reminder suggestion was already answered.",
}
PRIVATE_SESSION = {
    "code": "PRIVATE_SESSION",
    "message": "Reminders cannot be set from a private session.",
}
PUSH_UNAVAILABLE = {
    "code": "PUSH_UNAVAILABLE",
    "message": "This server does not send notifications.",
}
DELIVERY_CLOSED = {
    "code": "REMINDER_ALREADY_ANSWERED",
    "message": "That reminder was already answered.",
}


async def _owned_proposal(
    session: AsyncSession, user_id: str, message_id: UUID
) -> tuple[Message, dict[str, Any]]:
    """The reminder offered under one of the user's replies, still pending."""
    message = await session.get(Message, message_id)
    proposal = (message.message_metadata or {}).get("reminder_proposal") if message else None
    if message is None or message.user_id != user_id or not proposal:
        raise HTTPException(status_code=404, detail=PROPOSAL_NOT_FOUND)
    conversation = await conversations.get_owned(
        session=session, user_id=user_id, conversation_id=message.conversation_id
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail=PROPOSAL_NOT_FOUND)
    # Proposals are never made in private sessions; this guards the API too.
    if conversation.privacy_mode == "ephemeral":
        raise HTTPException(status_code=403, detail=PRIVATE_SESSION)
    if proposal.get("state") != "pending":
        raise HTTPException(status_code=409, detail=PROPOSAL_ANSWERED)
    return message, proposal


def _set_proposal_state(message: Message, state: str, reminder_id: UUID | None = None) -> None:
    metadata = dict(message.message_metadata or {})
    proposal = dict(metadata["reminder_proposal"], state=state)
    if reminder_id is not None:
        proposal["reminder_id"] = str(reminder_id)
    metadata["reminder_proposal"] = proposal
    # Reassigned, not mutated: JSON columns do not track in-place changes.
    message.message_metadata = metadata


@router.get("/users/me/reminders", response_model=ReminderList)
async def list_reminders(
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ReminderList:
    async with session.begin():
        rows = await repository.list_for_user(session=session, user_id=user_id)
        return ReminderList(reminders=[ReminderOut(**reminder_dict(row)) for row in rows])


@router.post("/users/me/reminders", response_model=ReminderOut, status_code=201)
async def create_reminder(
    payload: ReminderCreate,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ReminderOut:
    """Add a reminder from the Reminders page, or confirm one offered in chat
    (``proposal_message_id``): a reminder from chat is only saved here."""
    now = datetime.now(UTC)
    async with session.begin():
        await conversations.ensure_user(session=session, user_id=user_id)
        proposal_message = None
        if payload.proposal_message_id is not None:
            proposal_message, _ = await _owned_proposal(
                session, user_id, payload.proposal_message_id
            )
        if payload.kind == "check_in":
            # One daily check-in per user: a second request turns the
            # existing one on at the new time instead of adding another.
            existing = await repository.get_check_in(session=session, user_id=user_id)
            if existing is not None:
                row = await repository.update(
                    session=session,
                    row=existing,
                    changes={
                        "status": "active",
                        "time_of_day": payload.time_of_day,
                        "timezone": payload.timezone,
                    },
                    now=now,
                )
                if proposal_message is not None:
                    _set_proposal_state(proposal_message, "accepted", row.id)
                return ReminderOut(**reminder_dict(row))
        if await repository.count_listed(session=session, user_id=user_id) >= MAXIMUM_REMINDERS_PER_USER:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "TOO_MANY_REMINDERS",
                    "message": "You have the most reminders allowed. Please remove one first.",
                },
            )
        row = await repository.create(
            session=session,
            user_id=user_id,
            values=payload.model_dump(exclude={"proposal_message_id", "start_date"}),
            start_date=payload.start_date,
            source="chat" if proposal_message is not None else "settings_form",
            now=now,
        )
        if proposal_message is not None:
            _set_proposal_state(proposal_message, "accepted", row.id)
        return ReminderOut(**reminder_dict(row))


@router.post("/users/me/reminders/proposals/{message_id}/dismiss", status_code=204)
async def dismiss_proposal(
    message_id: UUID,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """"Not now" on a reminder offered in chat; it is not offered again."""
    async with session.begin():
        message, _ = await _owned_proposal(session, user_id, message_id)
        _set_proposal_state(message, "dismissed")
    return Response(status_code=204)


@router.get("/users/me/reminders/due", response_model=DueReminderList)
async def due_reminders(
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> DueReminderList:
    """Reminders waiting for an answer; the app polls this every minute."""
    async with session.begin():
        pairs = await repository.due_for_user(session=session, user_id=user_id)
        return DueReminderList(
            due=[
                DueReminder(
                    delivery_id=delivery.id,
                    reminder_id=reminder.id,
                    kind=reminder.kind,
                    title=reminder.title,
                    notes=reminder.notes,
                    time_of_day=reminder.time_of_day,
                    due_at=as_utc(delivery.due_at),
                    sent_at=as_utc(delivery.sent_at),
                    follow_up=delivery.follow_ups > 0,
                )
                for delivery, reminder in pairs
            ]
        )


@router.post(
    "/users/me/reminders/deliveries/{delivery_id}/response",
    response_model=DeliveryResult,
)
async def respond_to_reminder(
    delivery_id: UUID,
    payload: DeliveryResponse,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> DeliveryResult:
    """Done, Snooze (default 10 minutes) or Skip on a reminder card."""
    async with session.begin():
        result = await repository.respond(
            session=session,
            user_id=user_id,
            delivery_id=delivery_id,
            action=payload.action,
            minutes=payload.minutes,
            now=datetime.now(UTC),
        )
    if result is None:
        # Another user's delivery looks the same as an answered one from
        # outside, except that it is "not found".
        async with session.begin():
            owned = await repository.owns_delivery(
                session=session, user_id=user_id, delivery_id=delivery_id
            )
        raise HTTPException(
            status_code=409 if owned else 404,
            detail=DELIVERY_CLOSED if owned else NOT_FOUND,
        )
    response, snoozed_until = result
    return DeliveryResult(delivery_id=delivery_id, response=response, snoozed_until=snoozed_until)


@router.patch("/users/me/reminders/{reminder_id}", response_model=ReminderOut)
async def update_reminder(
    reminder_id: UUID,
    payload: ReminderUpdate,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ReminderOut:
    """Edit, pause (status "paused") or resume (status "active") a reminder."""
    async with session.begin():
        row = await repository.get_owned(session=session, user_id=user_id, reminder_id=reminder_id)
        if row is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        if payload.kind == "check_in" and row.kind != "check_in":
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "CHECK_IN_HAS_OWN_SWITCH",
                    "message": "The daily check-in is turned on with its own switch.",
                },
            )
        row = await repository.update(
            session=session,
            row=row,
            changes=payload.model_dump(exclude_unset=True),
            now=datetime.now(UTC),
        )
        return ReminderOut(**reminder_dict(row))


@router.delete("/users/me/reminders/{reminder_id}", status_code=204)
async def delete_reminder(
    reminder_id: UUID,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    async with session.begin():
        row = await repository.get_owned(session=session, user_id=user_id, reminder_id=reminder_id)
        if row is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        await repository.delete(session=session, row=row, now=datetime.now(UTC))
    return Response(status_code=204)


@router.get("/users/me/push", response_model=PushConfig)
async def push_config(user_id: str = Depends(get_current_user_id)) -> PushConfig:
    """The VAPID public key for ``pushManager.subscribe``; ``available`` is
    false when the server has no VAPID keys (reminders then show in the app only)."""
    config = vapid_config()
    return PushConfig(available=config is not None, public_key=config.public_key if config else None)


@router.put("/users/me/push/subscription", status_code=204)
async def save_push_subscription(
    payload: PushSubscriptionIn,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """"Notifications on this device" turned on: due reminders are pushed here."""
    if vapid_config() is None:
        raise HTTPException(status_code=503, detail=PUSH_UNAVAILABLE)
    async with session.begin():
        await conversations.ensure_user(session=session, user_id=user_id)
        await save_subscription(
            session,
            user_id=user_id,
            endpoint=payload.endpoint,
            p256dh=payload.keys.p256dh,
            auth=payload.keys.auth,
        )
    return Response(status_code=204)


@router.delete("/users/me/push/subscription", status_code=204)
async def delete_push_subscription(
    payload: PushSubscriptionRemove,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Turned off on this device. Only the user's own subscription is removed;
    an unknown endpoint is not an error."""
    async with session.begin():
        await delete_subscription(session, user_id=user_id, endpoint=payload.endpoint)
    return Response(status_code=204)
