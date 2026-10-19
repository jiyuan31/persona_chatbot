"""Saved vs. private ("ephemeral") conversations.

A private conversation is stored only so the chat can work while it is
open. It never appears in the history list, never feeds long-term memory,
conversation summaries or personalization, and is permanently deleted when
the user ends it or PRIVATE_SESSION_RETENTION_HOURS after its last message,
whichever comes first. Safety checks still run on every message.
"""

import os
from datetime import datetime, timedelta
from enum import Enum


class ConversationPrivacyMode(str, Enum):
    SAVED = "saved"
    EPHEMERAL = "ephemeral"


DEFAULT_RETENTION_HOURS = 24


def private_retention_hours() -> int:
    try:
        hours = int(
            os.getenv("PRIVATE_SESSION_RETENTION_HOURS", str(DEFAULT_RETENTION_HOURS))
        )
    except ValueError as exc:
        raise RuntimeError(
            "PRIVATE_SESSION_RETENTION_HOURS must be a whole number of hours."
        ) from exc
    if hours < 1 or hours > 168:
        raise RuntimeError(
            "PRIVATE_SESSION_RETENTION_HOURS must be between 1 and 168 (7 days)."
        )
    return hours


def private_expiry(last_activity: datetime) -> datetime:
    """When a private conversation is deleted if the user does not end it."""
    return last_activity + timedelta(hours=private_retention_hours())
