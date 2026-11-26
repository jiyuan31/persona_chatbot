"""How a game reacts to an answer, in the assistant's own speaking style.

Every right answer said "That’s right!" and every miss "Good try.", so the
games felt flat and unlike the assistant the person chose. Each style now
has several ways to say each, never the same one twice running, and a word
for a run of right answers. Misses stay kind in every style: never "Wrong".
"""

import random
from typing import Any

DEFAULT_STYLE = "calm_gentle"

# The persona's speaking_style values (backend/persona/definition.py).
# Calm and gentle has no exclamation marks, as its prompt asks of replies.
RIGHT: dict[str, tuple[str, ...]] = {
    "calm_gentle": (
        "That’s right.",
        "Yes, well done.",
        "That’s it.",
        "Nicely done.",
        "Well done, that’s right.",
    ),
    "cheerful_encouraging": (
        "That’s right!",
        "Spot on!",
        "Brilliant!",
        "Yes, well done!",
        "Lovely, that’s it!",
        "Exactly right!",
    ),
    "clear_practical": (
        "Correct.",
        "That’s right.",
        "Yes, correct.",
        "Right answer.",
    ),
}
# Kept short: a miss also says the answer and why, in about two lines. No
# "nearly" or "so close": with two groups to choose from, or an answer far
# off, it claimed a closeness that was not there.
MISS: dict[str, tuple[str, ...]] = {
    "calm_gentle": ("Good try.", "Not quite.", "Good guess.", "Not this one."),
    "cheerful_encouraging": ("Good try!", "Good effort!", "Never mind!", "Not quite!"),
    "clear_practical": ("Not quite.", "Not this one.", "Good try."),
}
# Said with the third right answer in a row and every one after it.
STREAK: dict[str, str] = {
    "calm_gentle": "That’s {n} in a row.",
    "cheerful_encouraging": "That’s {n} in a row!",
    "clear_practical": "{n} in a row.",
}
STREAK_FROM = 3
NUMBER_WORDS = {3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}

# The longest miss lead, for checking results still fit their two lines.
LONGEST_MISS = max((lead for leads in MISS.values() for lead in leads), key=len)


def style_of(user_context: dict[str, Any] | None) -> str:
    style = (user_context or {}).get("speaking_style")
    return style if style in RIGHT else DEFAULT_STYLE


def _pick(choices: tuple[str, ...], previous: str | None) -> str:
    """One of ``choices``, not the one the last result began with."""
    fresh = [c for c in choices if not (previous or "").startswith(c)]
    return random.choice(fresh or list(choices))


def right_answer(user_context: dict[str, Any] | None, *, previous: str | None, run: int) -> str:
    """The opening words for a right answer; ``run`` counts this one."""
    style = style_of(user_context)
    lead = _pick(RIGHT[style], previous)
    if run >= STREAK_FROM:
        lead = f"{lead} {STREAK[style].format(n=NUMBER_WORDS.get(run, run) if style != 'clear_practical' else run)}"
    return lead


def missed_answer(user_context: dict[str, Any] | None, *, previous: str | None) -> str:
    """The opening words for a miss, before the answer and why."""
    return _pick(MISS[style_of(user_context)], previous)


def run_of_right(responses: list[dict[str, Any]], key: str = "correct") -> int:
    """How many right answers in a row the latest ones are."""
    run = 0
    for response in reversed(responses):
        if not response.get(key):
            break
        run += 1
    return run
