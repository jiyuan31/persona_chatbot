"""A title from the user's own words, when the turn analysis gave none.

Titles come from the turn analysis (gmmar/analyzer.py TITLE_INSTRUCTION).
It sometimes leaves the title empty even for a plain topic, and the list
then showed "Talk freely · 8 December" for a conversation that began with
"Physical activities". A message that is already a short topic names the
conversation instead, as the user wrote it. The analysis's own title is
still preferred whenever it gives one, and a later turn may not replace
this one (it is a real title, unlike a mood stand-in).

Deliberately narrow, because the user's words are used unchanged: only a
short phrase that reads like a topic, never a question, a greeting, a
thanks, a reply-button phrase, or anything that may name or identify
someone (a capitalised word after the first, digits, an address).
"""

import re

MAXIMUM_WORDS = 5
MAXIMUM_LENGTH = 40

# What a first message may be without naming a topic.
_NOT_TOPICS = frozenset(
    {
        "hello", "hi", "hey", "hiya", "good morning", "good afternoon", "good evening",
        "how are you", "how are you doing", "thanks", "thank you", "thank you so much",
        "ok", "okay", "yes", "no", "sure", "fine", "not much", "nothing", "nothing much",
        "keep talking", "give advice", "pause here", "tell me more", "keep reflecting",
        "more options", "i don't know", "i dont know", "not sure", "bye", "goodbye",
    }
)
_WORD = re.compile(r"^[A-Za-z][A-Za-z'’-]*$")


def topic_title_from_message(message: str) -> str | None:
    """The message as a title if it is a short topic ("Physical activities"),
    with its first letter capitalised; otherwise None."""
    text = " ".join(message.split()).strip(" .!")
    if not text or len(text) > MAXIMUM_LENGTH or "?" in text:
        return None
    if text.lower().strip(" ,") in _NOT_TOPICS:
        return None
    words = text.split(" ")
    if not 2 <= len(words) <= MAXIMUM_WORDS:
        return None
    if not all(_WORD.match(word.strip(",")) for word in words):
        return None  # digits, symbols, other scripts: not used as they are
    if any(word[0].isupper() for word in words[1:]):
        return None  # likely a name or place ("Visiting Margaret")
    if words[0].lower() in {"i", "i'm", "im", "my", "we", "you"}:
        return None  # a sentence about someone, not a topic ("I'm tired")
    return text[0].upper() + text[1:]
