"""The assistant's opening message, sent before the user types.

Greetings are fixed templates, not model output: instant, free, the same
every time and never unsafe. They use only the persona name, the user's
preferred name and the time of day, never memories, so they are also right
for private sessions.

The client picks ``variant`` (any number; it wraps around) and sends its
local hour. The preview on the empty screen and the message saved when the
conversation is created come from the same inputs, so they match.
"""

from ..gmmar.initiative import FollowUpFrequency
from ..gmmar.session_modes import SessionType

# Each greeting asks at most one question (MAXIMUM_QUESTIONS_PER_TURN).
_ASKING = {
    SessionType.TALK: (
        "{hello}. I'm {assistant}. What's on your mind today?",
        "{hello}! I'm {assistant}, and I'm glad you're here. What would you like to talk about?",
        "{hello}. I'm {assistant}. How are you doing today?",
    ),
    SessionType.JOURNAL: (
        "{hello}. I'm {assistant}. Take your time. How was your day?",
        "{hello}. I'm {assistant}, and I'm here to listen. What stood out about your day?",
    ),
    SessionType.INFORMATION: (
        "{hello}. I'm {assistant}. What would you like to know?",
        "{hello}! I'm {assistant}. What question can I help with today?",
    ),
    SessionType.PLAN: (
        "{hello}. I'm {assistant}. What small step would you like to work on?",
        "{hello}! I'm {assistant}. Is there one small thing you'd like to plan together?",
    ),
}

# For "Only when needed" follow-up questions: no question at all.
_QUIET = {
    SessionType.TALK: (
        "{hello}. I'm {assistant}. I'm here whenever you're ready to talk.",
    ),
    SessionType.JOURNAL: (
        "{hello}. I'm {assistant}. Share as much or as little as you like. I'm here to listen.",
    ),
    SessionType.INFORMATION: (
        "{hello}. I'm {assistant}. Ask me anything you'd like to know.",
    ),
    SessionType.PLAN: (
        "{hello}. I'm {assistant}. Tell me what you'd like to work on, and we'll take it one small step at a time.",
    ),
}


# The "Talk freely" greeting that asks how the user is, used when the client
# asks for it (``ask_mood``): mood buttons are shown under it, at most once a
# day (frontend-next/lib/moodGreeting.ts).
_MOOD_ASKING = "{hello}. I'm {assistant}. How are you doing today?"


def greeting_asks_mood(
    *,
    session_type: SessionType,
    follow_up_frequency: FollowUpFrequency,
    focus: str = "self",
    ask_mood: bool = False,
) -> bool:
    """Whether the greeting asks how the user is, with mood buttons under it.

    Only a "Talk freely" greeting about the user themself, and never with
    "Only when needed" follow-up questions, whose greetings ask nothing.
    """
    return (
        ask_mood
        and session_type == SessionType.TALK
        and focus != "care"
        and follow_up_frequency != FollowUpFrequency.ONLY_WHEN_NEEDED
    )


# "Help caring for someone" conversations (caregiver mode); talk only.
_CARE_ASKING = (
    "{hello}. I'm {assistant}. What's happening with the person you care for today?",
    "{hello}. I'm {assistant}. How can I help with caring for your loved one today?",
)
_CARE_QUIET = (
    "{hello}. I'm {assistant}. Tell me what's happening with the person you care for, whenever you're ready.",
)


def time_of_day_hello(local_hour: int | None) -> str:
    if local_hour is None:
        return "Hello"
    if 5 <= local_hour < 12:
        return "Good morning"
    if 12 <= local_hour < 18:
        return "Good afternoon"
    if 18 <= local_hour < 23:
        return "Good evening"
    return "Hello"


def render_greeting(
    *,
    session_type: SessionType,
    assistant_name: str,
    preferred_name: str | None,
    follow_up_frequency: FollowUpFrequency,
    local_hour: int | None = None,
    variant: int = 0,
    focus: str = "self",
    ask_mood: bool = False,
) -> str:
    hello = time_of_day_hello(local_hour)
    name = " ".join((preferred_name or "").split())
    if name:
        hello = f"{hello}, {name}"
    quiet = follow_up_frequency == FollowUpFrequency.ONLY_WHEN_NEEDED
    if greeting_asks_mood(
        session_type=session_type,
        follow_up_frequency=follow_up_frequency,
        focus=focus,
        ask_mood=ask_mood,
    ):
        templates = (_MOOD_ASKING,)
    elif focus == "care" and session_type == SessionType.TALK:
        templates = _CARE_QUIET if quiet else _CARE_ASKING
    else:
        templates = (_QUIET if quiet else _ASKING)[session_type]
    template = templates[variant % len(templates)]
    return template.format(hello=hello, assistant=assistant_name.strip() or "your assistant")
