"""How well a reply is backed by approved sources, decided in code.

The state is worked out from facts the backend already has (was this a
health question, which sources were validly cited, what the model said the
sources do not cover), never from the model rating its own confidence.
"""

import re
from enum import Enum

from .models import KnowledgeCitation

# Without a turn analysis, a message counts as a question if it has a
# question mark or starts like one.
_QUESTION_START = re.compile(
    r"^\s*(?:how|what|when|which|who|why|where|should|can|could|is|are|do|does|"
    r"will|would|may|tell me|explain)\b",
    re.IGNORECASE,
)


def asks_for_information(
    *,
    message: str,
    intent: str | None,
    requests_advice: bool = False,
) -> bool:
    """Whether the user asked something sources should answer.

    ``intent`` is TurnAnalysis.intent, or None when no analysis is available.
    """
    if intent is not None:
        return requests_advice or intent in {"information_request", "advice_request"}
    return "?" in message or bool(_QUESTION_START.match(message))


class Grounding(str, Enum):
    # Not a health question (or retrieval did not apply): show nothing.
    NONE = "none"
    # Answered from approved sources that were cited.
    SOURCED = "sourced"
    # Cited approved sources, but they only answer part of the question.
    PARTIAL = "partial"
    # A health question that no approved source answered.
    UNSOURCED = "unsourced"


def determine_grounding(
    *,
    health_question: bool,
    citations: list[KnowledgeCitation],
    not_covered: str | None,
    asked: bool = True,
    answered: bool = True,
) -> Grounding:
    """``health_question``: a health topic was found for the turn.
    ``asked``: the user asked something ("Thanks, that helps" after a sleep
    question did not), so a missing source is worth pointing out.
    ``answered``: the reply gave information or suggestions. One that only
    asks ("Would you like some ideas?") or reflects states no health facts,
    so "Not from approved sources" would warn about nothing.
    """
    if not health_question:
        return Grounding.NONE
    if not citations:
        return Grounding.UNSOURCED if asked and answered else Grounding.NONE
    if not_covered:
        return Grounding.PARTIAL
    return Grounding.SOURCED
