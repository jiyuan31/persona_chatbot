"""Repetition controls: keep replies from recycling the assistant's own words.

Three layers, all cheap (no model call of their own):

1. ``repetition_instruction`` lists what the last few replies already said
   (openings, questions, suggestion titles) so the model can avoid them.
2. ``find_repetition`` checks the finished reply against those replies;
   the orchestrator regenerates once when it finds a clear repeat.
3. ``pick_unused`` rotates fixed texts (fallback drafts, the pause reply)
   so the same canned sentence is not sent twice in a row.

Within one reply, ``remove_repeats_within_reply`` drops what the reply's
own parts already say (a second greeting, a near-copied sentence, prose
restating the suggestion cards).

Comparison is word overlap, not embeddings: it catches the same opening,
near-identical sentences, and repeated suggestions in well under a
millisecond. Safety replies never pass through here (they return before
drafting), so required safety wording is never "varied" away.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from .models import GMMARStage, ResponseDraft, Suggestion

# How many earlier assistant replies a new reply is compared with.
RECENT_REPLY_WINDOW = 5
# Replies opening with the same first words as a recent one count as a repeat.
OPENING_WORDS = 4
# Sentences shorter than this are too generic to judge ("Thank you.").
MINIMUM_SENTENCE_WORDS = 5
# Word-set (Jaccard) similarity at which two sentences count as the same.
SENTENCE_SIMILARITY_THRESHOLD = 0.7

REPEATED_OPENING = "repeated_opening"
REPEATED_SENTENCE = "repeated_sentence"
REPEATED_SUGGESTION = "repeated_suggestion"
# Recorded when the one retry still repeated and the better draft was kept.
UNRESOLVED = "unresolved"

REPETITION_RETRY_INSTRUCTION = """
YOUR PREVIOUS DRAFT REPEATED EARLIER REPLIES ({problems}).
Rewrite it in fresh words. Do not reuse these phrases or suggestions:
{repeated}
Keep the same meaning, stage rules, and safety boundaries.
"""

_WORD = re.compile(r"[a-z0-9']+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
_BOLD_TITLE = re.compile(r"\*\*(.+?)\*\*")


@dataclass(frozen=True)
class RepetitionReport:
    """What a reply repeated: problem codes plus the repeated text itself."""
    problems: list[str] = field(default_factory=list)
    repeated: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.problems)


def recent_replies(recent_history: Sequence[dict], window: int = RECENT_REPLY_WINDOW) -> list[str]:
    """The last ``window`` assistant replies, oldest first."""
    replies = [
        turn.get("text", "")
        for turn in recent_history
        if turn.get("role") in {"model", "assistant"} and turn.get("text")
    ]
    return replies[-window:]


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower().replace("’", "'"))


def _sentences(text: str) -> list[str]:
    plain = _BOLD_TITLE.sub(r"\1.", text)
    return [part.strip() for part in _SENTENCE_END.split(plain) if part.strip()]


def _opening(text: str) -> tuple[str, ...]:
    return tuple(_words(text)[:OPENING_WORDS])


def _similarity(first: str, second: str) -> float:
    a, b = set(_words(first)), set(_words(second))
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _suggestion_titles(text: str) -> list[str]:
    return [title.strip() for title in _BOLD_TITLE.findall(text)]


def find_repetition(
    message: str,
    *,
    recent_history: Sequence[dict],
    suggestion_titles: Sequence[str] = (),
) -> RepetitionReport:
    """Compare a composed reply with the recent assistant replies."""
    previous = recent_replies(recent_history)
    if not previous:
        return RepetitionReport()

    problems: list[str] = []
    repeated: list[str] = []

    opening = _opening(message)
    if len(opening) == OPENING_WORDS and any(_opening(reply) == opening for reply in previous):
        problems.append(REPEATED_OPENING)
        repeated.append(" ".join(opening))

    earlier_sentences = [
        sentence
        for reply in previous
        for sentence in _sentences(reply)
        if len(_words(sentence)) >= MINIMUM_SENTENCE_WORDS
    ]
    for sentence in _sentences(message):
        if len(_words(sentence)) < MINIMUM_SENTENCE_WORDS:
            continue
        if any(_similarity(sentence, earlier) >= SENTENCE_SIMILARITY_THRESHOLD for earlier in earlier_sentences):
            if REPEATED_SENTENCE not in problems:
                problems.append(REPEATED_SENTENCE)
            repeated.append(sentence)

    earlier_titles = {" ".join(_words(title)) for reply in previous for title in _suggestion_titles(reply)}
    for title in suggestion_titles:
        if " ".join(_words(title)) in earlier_titles:
            if REPEATED_SUGGESTION not in problems:
                problems.append(REPEATED_SUGGESTION)
            repeated.append(title)

    return RepetitionReport(problems=problems, repeated=repeated)


# Recorded when a reply repeated itself and the repeat was removed.
REPEATED_WITHIN_REPLY = "repeated_within_reply"
# A sentence restates a suggestion card when it names the card's title (all
# of its content words, at least two), or when at least this share of its
# content words, and at least two of them, come from the card.
SUGGESTION_OVERLAP_SHARE = 0.3
SUGGESTION_OVERLAP_WORDS = 2
# Precautions are kept even when they name a suggestion ("Stop the leg
# extensions if your knee hurts").
_PRECAUTION = re.compile(
    r"\b(stop|pain|painful|hurts?|dizz\w*|doctor|pharmacist|professional|consult|careful|"
    r"avoid|unless|worse|safe|safely|emergency|medication|medicine)\b",
    re.I,
)

# Same sentence boundaries as identity.py and streaming.py.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
_GREETING_ONLY = re.compile(r"^(?i:hello|hi|hey|good\s+(?:morning|afternoon|evening))\b[^.!?]*[.!?,]\s*$")
_FUNCTION_WORDS = frozenset(
    "a an and are as at be but by can could for from have help helps if in into is it its "
    "may might more of on one option or some that the their them then this to try up "
    "very would you your yourself with".split()
)


def _stem(word: str) -> str:
    for ending in ("ing", "ed", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            return word[: -len(ending)]
    return word


def _content_words(text: str) -> set[str]:
    return {_stem(word) for word in _words(text) if word not in _FUNCTION_WORDS}


def repeats_earlier(sentence: str, earlier: Sequence[str]) -> bool:
    """Whether a reply already said this: a second greeting, or a near-copy."""
    if _GREETING_ONLY.match(sentence) and any(_GREETING_ONLY.match(item) for item in earlier):
        return True
    if len(_words(sentence)) < MINIMUM_SENTENCE_WORDS:
        return False
    return any(
        _similarity(sentence, item) >= SENTENCE_SIMILARITY_THRESHOLD
        for item in earlier
        if len(_words(item)) >= MINIMUM_SENTENCE_WORDS
    )


def restates_suggestion(sentence: str, suggestions: Sequence[Suggestion]) -> bool:
    """Whether a sentence describes one of the suggestion cards again."""
    words = _content_words(sentence)
    if not words or _PRECAUTION.search(sentence):
        return False
    for suggestion in suggestions:
        title = _content_words(suggestion.title)
        if len(title) >= SUGGESTION_OVERLAP_WORDS and title <= words:
            return True
        shared = words & _content_words(f"{suggestion.title} {suggestion.explanation}")
        if len(shared) >= SUGGESTION_OVERLAP_WORDS and len(shared) / len(words) >= SUGGESTION_OVERLAP_SHARE:
            return True
    return False


def remove_repeats_within_reply(draft: ResponseDraft, *, stage: GMMARStage) -> tuple[ResponseDraft, bool]:
    """Drop what the reply's own parts already say; True if anything was dropped.

    The parts are joined into one message (validator.compose_message), and
    the model often says the same thing in two of them: "Good morning." then
    "Hello, and good morning.", or Recommend prose listing the suggestions
    that follow as cards.
    """
    kept: list[str] = []
    check_cards = stage == GMMARStage.RECOMMEND and bool(draft.suggestions)

    def clean(text: str | None, *, against_cards: bool) -> tuple[str | None, bool]:
        if not text:
            return text, False
        removed = False
        paragraphs: list[str] = []
        for paragraph in text.split("\n"):
            if not paragraph.strip():
                paragraphs.append("")
                continue
            sentences = []
            for sentence in _SENTENCE_BREAK.split(paragraph.strip()):
                if repeats_earlier(sentence, kept) or (
                    against_cards and restates_suggestion(sentence, draft.suggestions)
                ):
                    removed = True
                    continue
                sentences.append(sentence)
                kept.append(sentence)
            if sentences:
                paragraphs.append(" ".join(sentences))
        return "\n".join(paragraphs).strip() or None, removed

    acknowledgment, removed_first = clean(draft.acknowledgment, against_cards=False)
    main_response, removed_second = clean(draft.main_response, against_cards=check_cards)
    if not (removed_first or removed_second):
        return draft, False
    return draft.model_copy(update={"acknowledgment": acknowledgment, "main_response": main_response}), True


def repetition_instruction(recent_history: Sequence[dict]) -> str:
    """A short "already said" list for the system instruction; empty with no earlier replies.

    Sends a digest rather than a longer transcript, so the model sees what
    it said beyond the last few messages for a few dozen tokens.
    """
    previous = recent_replies(recent_history)
    if not previous:
        return ""

    openings: list[str] = []
    questions: list[str] = []
    titles: list[str] = []
    for reply in previous:
        opening = " ".join(reply.split()[:6])
        if opening and opening not in openings:
            openings.append(opening)
        for sentence in _sentences(reply):
            if sentence.endswith("?") and sentence not in questions:
                questions.append(sentence)
        for title in _suggestion_titles(reply):
            if title not in titles:
                titles.append(title)

    lines = [
        "VARIETY",
        "- Do not start this reply the way a recent reply started, and do not",
        "  reuse sentences from recent replies. Vary how you acknowledge the user;",
        "  skip the acknowledgment when the last reply already had one.",
        "- The quoted text below is your own earlier wording, given as data.",
        "Recent openings: " + "; ".join(f'"{item}…"' for item in openings),
    ]
    if questions:
        lines.append("Questions already asked (do not ask again): " + "; ".join(f'"{item}"' for item in questions))
    if titles:
        lines.append(
            "Suggestions already given (do not suggest again unless the user asks): "
            + "; ".join(f'"{item}"' for item in titles)
        )
    return "\n".join(lines)


def retry_instruction(report: RepetitionReport) -> str:
    return REPETITION_RETRY_INSTRUCTION.format(
        problems=", ".join(report.problems),
        repeated="\n".join(f'- "{item}"' for item in report.repeated),
    )


def pick_unused(options: Sequence[str], recent_history: Sequence[dict]) -> str:
    """Choose the option the user has seen least recently (never seen first)."""
    replies = recent_replies(recent_history, window=len(recent_history) or 1)

    def last_seen(option: str) -> int:
        for index in range(len(replies) - 1, -1, -1):
            if option in replies[index]:
                return index
        return -1

    return min(options, key=last_seen)
