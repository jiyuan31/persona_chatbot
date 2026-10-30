"""Hold a reply to the answer length the user chose.

The prompt asks for the length (persona/renderer.py), but replies still ran
over Short's limit by 10 to 20 words, nearly always in the acknowledgment
and the closing question added around a full answer. So the limit is also
enforced here, without a model call: drop an optional question first, then
the acknowledgment. The main response is never cut, and an Ask or Greeting
reply keeps its question (there it is the point of the reply).

The question goes first because it is never streamed (streaming.py), while
the acknowledgment may already be on screen: removing it then would make
text the user has read vanish when the final reply replaces the stream. A
streamed acknowledgment is therefore kept, even if that leaves the reply one
sentence over the limit.
"""

import re

from ..persona.definition import ANSWER_LENGTHS
from .models import GMMARStage, ResponseDraft

_WORD = re.compile(r"[^\W\d_](?:[^\W_]|['’-])*|\d+", re.UNICODE)
_CJK = re.compile(r"[㐀-鿿豈-﫿]")

# Stages whose question is the reply's purpose.
_QUESTION_STAGES = {GMMARStage.ASK, GMMARStage.GREETING}


def word_limit(response_length: object) -> int | None:
    """The limit for a response_length value; None for an unknown one."""
    length = ANSWER_LENGTHS.get(response_length) if isinstance(response_length, str) else None
    return length.limit if length is not None else None


def counted_words(text: str | None) -> int:
    """Words, with Chinese counted at two characters per word."""
    if not text:
        return 0
    cjk = len(_CJK.findall(text))
    latin = len(_WORD.findall(_CJK.sub(" ", text)))
    return latin + (cjk + 1) // 2


def reply_words(draft: ResponseDraft) -> int:
    """What the limit covers: acknowledgment, main response and question."""
    return sum(counted_words(part) for part in (draft.acknowledgment, draft.main_response, draft.question))


def fit_length(
    draft: ResponseDraft,
    *,
    stage: GMMARStage,
    limit: int | None,
    keep_acknowledgment: bool = False,
) -> ResponseDraft:
    """The draft within ``limit`` words where that is possible without
    touching the main response; otherwise as close as it gets.

    ``keep_acknowledgment``: the acknowledgment was already streamed to
    the user, so it stays."""
    if limit is None or reply_words(draft) <= limit:
        return draft
    if draft.question and stage not in _QUESTION_STAGES:
        draft = draft.model_copy(update={"question": None})
    if reply_words(draft) > limit and draft.acknowledgment and draft.main_response and not keep_acknowledgment:
        draft = draft.model_copy(update={"acknowledgment": None})
    return draft
