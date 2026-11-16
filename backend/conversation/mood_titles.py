"""A stand-in title for a conversation that starts with a mood button.

Titles name a topic (gmmar/analyzer.py), so "I'm doing okay." from a mood
button gives none, and the conversation list showed several alike
"Talk freely · 14 November". Until there is a topic, the mood names it
instead. It is only a stand-in: while the title is still one of these, each
turn asks for a topic again, and the first one replaces it. A title the user
typed is never replaced (a rename to exactly one of these is the only way to
look like one, and is then treated the same way).

English only, like the buttons' own sentences (frontend-next/lib/caregiving.ts).
"""

# Keys are CHECK_IN_MOODS (gmmar/caregiving.py). Kept apart from the
# analyzer's own gentle titles ("A hard day"), so a title it chose is never
# taken for a stand-in.
MOOD_TITLES = {
    "okay": "Doing okay today",
    "tired": "Feeling tired today",
    "struggling": "Having a hard day",
}

_STAND_INS = frozenset(MOOD_TITLES.values())


def mood_title(mood: str | None) -> str | None:
    """The stand-in title for a tapped mood, if there is one."""
    return MOOD_TITLES.get(mood) if mood else None


def is_mood_title(title: str | None) -> bool:
    """Whether ``title`` is a stand-in that a topic may still replace."""
    return title in _STAND_INS
