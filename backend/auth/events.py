"""Counting how people start: the Welcome screen and sign-ins (SignInEvent).

Only the step, where it started and, for a finished sign-in, whether the
account already existed. Nothing about who; see backend/auth/report.py.
"""

import uuid
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import SignInEvent


SignInSource = Literal["welcome", "account", "hint"]
SIGN_IN_EVENTS = ("welcome_shown", "welcome_guest", "sign_in_started", "sign_in_completed")


def record_sign_in_event(
    session: AsyncSession,
    *,
    event: str,
    source: str | None,
    flow_id: uuid.UUID | None = None,
    returning_account: bool | None = None,
) -> None:
    """Added to the caller's transaction, so it is kept only if that step is."""
    if event not in SIGN_IN_EVENTS:
        raise ValueError(f"Unknown sign-in event {event!r}.")
    session.add(
        SignInEvent(
            event=event,
            source=source,
            flow_id=flow_id,
            returning_account=returning_account,
        )
    )
