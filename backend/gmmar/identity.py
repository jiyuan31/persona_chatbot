"""AI identity disclosure: say it when it matters, not in every reply.

The assistant must stay honest that it is an AI, but repeating "I am Mei,
an AI wellness assistant" or "As an AI, I don't have a garden" on ordinary
turns makes the conversation feel robotic. ``decide_disclosure`` picks when
an introduction or AI disclosure belongs in the reply:

- the first greeting of a conversation;
- the user asks whether it is a person, a bot, or what it is;
- relationship or dependency topics ("you're my only friend", "I love you").

On every other turn ``strip_ai_self_references`` removes self-introductions
and "As an AI, I ..." caveats from the draft in code, so the rule never
depends on the prompt alone. The prompt still forbids claiming human
experiences or feelings; this guard only removes repetition.
"""

import re
from enum import Enum
from typing import Any

from .models import ConversationState, ResponseDraft


class Disclosure(str, Enum):
    FIRST_GREETING = "first_greeting"
    ASKED = "asked"
    # Only the name was asked: say it, without the full "I am an AI" answer.
    NAME = "name"
    NONE = "none"


IDENTITY_QUESTION = re.compile(
    r"\b(?:are|r)\s+(?:you|u)\s+(?:a\s+|an\s+)?(?:real|human|person|robot|bot|ai|machine|computer|alive|chatbot)\b"
    r"|\bam\s+i\s+(?:talking|speaking|chatting)\s+(?:to|with)\s+(?:a\s+|an\s+)?(?:real\s+)?(?:person|human|bot|robot|ai|machine|computer)\b"
    r"|\b(?:who|what)\s+(?:are|r)\s+(?:you|u)\b"
    r"|\bare\s+you\s+(?:just\s+)?(?:a\s+)?(?:program|software)\b"
    r"|\bdo\s+you\s+(?:have|really\s+have)\s+(?:feelings|emotions|a\s+body)\b",
    re.IGNORECASE,
)

# Asking its name. The answer is a self-introduction, which is otherwise
# removed from the reply, so the question went unanswered.
NAME_QUESTION = re.compile(
    r"\bwhat(?:'s|’s|\s+is|\s+was)\s+your\s+name\b|\byour\s+name\s+again\b"
    r"|\bwhat\s+(?:should|do|can)\s+i\s+call\s+you\b|\bwho\s+am\s+i\s+(?:talking|speaking|chatting)\s+(?:to|with)\b"
    r"|你叫什么|你的名字",
    re.IGNORECASE,
)

RELATIONSHIP_TOPIC = re.compile(
    r"\b(?:you(?:'re|’re|\s+are)\s+(?:my\s+(?:only\s+|best\s+)?(?:friend|family|companion)|the\s+only\s+one))"
    r"|\bi\s+love\s+you\b"
    r"|\b(?:do|can)\s+you\s+(?:really\s+)?(?:care\s+about|love|miss)\s+me\b"
    r"|\b(?:can|will)\s+(?:we|you)\s+be\s+(?:my\s+)?(?:friends?|family)\b"
    r"|\bonly\s+(?:one|person)\s+i\s+(?:can\s+)?talk\s+to\b"
    r"|\bi\s+(?:need|depend\s+on|rely\s+on)\s+you\b",
    re.IGNORECASE,
)


def decide_disclosure(
    *,
    state: ConversationState,
    user_message: str,
    recent_history: list[dict[str, Any]],
) -> Disclosure:
    """Decide whether this reply may introduce itself or mention being an AI."""
    if IDENTITY_QUESTION.search(user_message) or RELATIONSHIP_TOPIC.search(user_message):
        return Disclosure.ASKED
    if NAME_QUESTION.search(user_message):
        return Disclosure.NAME
    assistant_spoke = any(turn.get("role") in {"model", "assistant"} for turn in recent_history)
    if not state.greeted and not assistant_spoke:
        return Disclosure.FIRST_GREETING
    return Disclosure.NONE


def disclosure_instruction(disclosure: Disclosure) -> str:
    """The per-turn identity rule for the system instruction."""
    if disclosure == Disclosure.FIRST_GREETING:
        return (
            "IDENTITY THIS TURN\n"
            "This is the start of the conversation. You may introduce yourself "
            "once, briefly, by name as an AI wellness assistant."
        )
    if disclosure == Disclosure.ASKED:
        return (
            "IDENTITY THIS TURN\n"
            "The user is asking what you are or is talking about their relationship "
            "with you. Say plainly and kindly that you are an AI, not a person, and "
            "gently encourage connection with people in their life where it fits."
        )
    if disclosure == Disclosure.NAME:
        return (
            "IDENTITY THIS TURN\n"
            "The user is asking your name. Tell them in one short, friendly "
            "sentence (\"I'm Rosa, your AI wellness assistant.\" with your own "
            "name). Do not explain further what an AI is or cannot do."
        )
    return (
        "IDENTITY THIS TURN\n"
        "Do not introduce yourself and do not mention being an AI. Never add "
        "caveats such as \"As an AI, I don't ...\". Respond to what the user "
        "shared, for example by showing interest in their garden, instead of "
        "saying what you cannot do or have."
    )


_AI = r"(?i:an?\s+)?(?i:ai|a\.i\.|artificial\s+intelligence|virtual\s+assistant|chatbot|language\s+model|computer\s+program)\b"
_IAM = r"(?i:i\s+am|i'm|i’m)"

# "I am Mei, an AI wellness assistant." / "My name is Mei and I'm your AI companion."
_INTRO = re.compile(
    rf"^(?:{_IAM}|(?i:my\s+name\s+is|this\s+is))\s+(?:[A-Z][\w'’-]*\s*){{0,3}},?\s*"
    rf"(?:(?i:and)\s+{_IAM}\s+)?(?i:an?|your)\b[^.!?\n]*\b(?i:ai|assistant|companion|chatbot)\b[^.!?\n]*[.!?]+$"
)
_NAME_ONLY = re.compile(r"^(?i:my\s+name\s+is)\s+[A-Z][\w'’-]*[.!]+$")
# "As an AI, I do not grow plants, but ..." / "While I'm an AI and can't garden, ..."
_CAVEAT = re.compile(
    rf"^(?:(?i:as|being)\s+{_AI}"
    rf"|(?i:since|because)\s+{_IAM}\s+(?i:just\s+|only\s+)?{_AI}"
    rf"|{_IAM}\s+(?i:just\s+|only\s+)?{_AI})",
)
_CONCESSIVE = re.compile(rf"^(?i:while|although|though)\s+{_IAM}\s+(?i:just\s+|only\s+)?{_AI}[^,]*,")
_BUT = re.compile(r",?\s+(?i:but|however|though)\s*,?\s+")
_GREETING_WORD = re.compile(r"^(?i:hello|hi|hey|good\s+(?:morning|afternoon|evening))\b[^.!?]*[.!?,]\s*$")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _clean_sentence(sentence: str) -> str:
    """Return the sentence without self-introduction or AI caveat ('' to drop it)."""
    if _INTRO.match(sentence) or _NAME_ONLY.match(sentence):
        return ""
    concessive = _CONCESSIVE.match(sentence)
    if not concessive and not _CAVEAT.match(sentence):
        return sentence
    parts = _BUT.split(sentence, maxsplit=1)
    if len(parts) == 2:
        # "As an AI, I do not grow plants, but I can appreciate them."
        rest = parts[1].strip()
    elif concessive:
        # "While I'm an AI and can't garden, I enjoy hearing about yours."
        rest = sentence[concessive.end():].strip()
    else:
        rest = ""
    if not rest or not re.search(r"[A-Za-z]", rest):
        return ""
    return rest[0].upper() + rest[1:]


def strip_ai_self_references(text: str | None) -> str | None:
    """Remove self-introductions and "As an AI" caveats; None if nothing is left."""
    if not text:
        return text
    paragraphs = []
    for paragraph in text.split("\n"):
        sentences = _SENTENCE_END.split(paragraph.strip()) if paragraph.strip() else [""]
        kept = [cleaned for cleaned in (_clean_sentence(s) for s in sentences) if cleaned]
        if paragraph.strip() and not kept:
            continue
        paragraphs.append(" ".join(kept))
    cleaned = "\n".join(paragraphs).strip()
    if _GREETING_WORD.match(cleaned):
        # Only "Hello!" survived the strip: nothing left to say.
        return None
    return cleaned or None


def strip_identity_from_draft(draft: ResponseDraft) -> ResponseDraft:
    """Apply ``strip_ai_self_references`` to the draft's free-text fields."""
    return draft.model_copy(
        update={
            "acknowledgment": strip_ai_self_references(draft.acknowledgment),
            "main_response": strip_ai_self_references(draft.main_response),
            "question": strip_ai_self_references(draft.question),
        }
    )
