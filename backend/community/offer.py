"""When a reply offers "Find a group" under it.

The offer is a card the user can open or dismiss, never part of the reply
text, and never pushed on someone in difficulty:

- "asked": the user asked about groups, clubs or meeting people. Always
  offered (when there are groups to show).
- "lonely": the user said they feel lonely or cut off. Offered at most once
  every ``LONELY_OFFER_COOLDOWN``, and only with *Track my mood* on, since
  it is decided from how the user feels.

Never on a safety-flagged turn (the safety reply comes first), in a
*Reflect on my day* session (a space to reflect, not to be redirected), or
when no reviewed group exists for the user's country.
"""

from datetime import datetime, timedelta
from enum import Enum

from ..gmmar.models import Subject, TurnAnalysis
from ..gmmar.session_modes import SessionType
from ..safety.models import SafetyLevel


LONELY_OFFER_COOLDOWN = timedelta(days=7)


class GroupOffer(str, Enum):
    ASKED = "asked"
    LONELY = "lonely"


def decide_group_offer(
    *,
    analysis: TurnAnalysis | None,
    safety_level: SafetyLevel | None,
    session_type: SessionType,
    mood_tracking: bool,
    has_groups: bool,
    last_lonely_offer_at: datetime | None,
    now: datetime,
) -> GroupOffer | None:
    if analysis is None or not has_groups:
        return None
    if session_type == SessionType.JOURNAL:
        return None
    if safety_level is not None and safety_level != SafetyLevel.NONE:
        return None
    if analysis.asks_about_groups:
        return GroupOffer.ASKED
    if (
        mood_tracking
        and analysis.feels_lonely
        and analysis.subject in (Subject.SELF, Subject.BOTH)
        and (
            last_lonely_offer_at is None
            or now - last_lonely_offer_at >= LONELY_OFFER_COOLDOWN
        )
    ):
        return GroupOffer.LONELY
    return None
