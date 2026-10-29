"""Find advice sentences in a reply.

Advice is a sentence that encourages the user (or the person they care for)
to do something: "Try to keep your bedroom cool", "Establishing a routine can
help…". Information ("Adults need seven hours"), descriptions ("Walking can
clear your mind"), offers ("Would you like a few ideas?") and the deliberate
support and safety lines ("It can help to talk with your doctor") are not.

Measured with scripts/measure_advice.py. Written against
tests/data/advice_labels.json; on the held-out replies
(advice_labels_heldout.json) it caught 1 of 4 advice sentences and 2 of
its 3 flags were wrong. Not used to change replies, and not accurate
enough to.
"""

import re

# Split only where whitespace follows, so "1.6 liters" and "FoodSafety.gov"
# stay one sentence.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+|\n+")

# Seeing a professional, calling for help, support services: wanted in any
# stage, never trimmed as advice.
SUPPORT = re.compile(
    r"\b(?:doctor|gp|nurse|pharmacist|healthcare (?:professional|provider)|health professional|"
    r"emergency|helpline|crisis line|support (?:service|group|line)|carers?'? support|respite|"
    r"social worker|counsel+or|therapist)\b",
    re.IGNORECASE,
)

# Requests aimed at the conversation itself, not something to do.
_CONVERSATION = re.compile(
    r"\byou (?:can|could|are welcome to|may) (?:also )?(?:tell|share|ask|talk|let me|come back|return|"
    r"write|type|say|keep (?:talking|chatting))\b",
    re.IGNORECASE,
)

_PATTERNS = [
    # The phrasing already caught in journaling.
    r"\byou (?:could|should|might|may) (?:want to |also )?(?:try|consider|start|make|set)",
    r"\btry to\b|\bi (?:would )?(?:suggest|recommend)\b|\bit (?:might|may|could) help (?:to|if)\b",
    r"\bone (?:option|idea|thing you could do|thing that helps) is\b|\bconsider (?:trying|making|setting)\b",
    r"\bhere (?:are|is) (?:some|a few|a|one) (?:simple |quick |gentle )?(?:tips?|ideas?|suggestions?)\b",
    # An instruction: "Focus on…", "Wear…", "Go slowly…".
    r"^(?:please )?(?:try|focus on|make sure|remember to|be sure to|don'?t forget to|wear|bring|drink|eat|"
    r"avoid|start|set aside|set|take|aim|choose|consider|add|use|spend|limit|stay|go|plan|serve|stop|"
    r"slow down|keep|answer|give|put|place|write down|check|ask (?:her|him|them))\b",
    r"\b(?:,|and|then) (?:try|avoid|wear|bring|drink|stop|keep|take) \w+",
    # "You can use whatever vegetables…", "you might want to try…".
    r"\byou (?:can|could|might|may) (?:also |still |even )?(?:want to )?"
    r"(?!be\b|see\b|feel\b|find\b|enjoy\b|have\b|get\b)[a-z]+\b",
    # "It's a good idea to…", "It is wise to…".
    r"\bit(?:'s| is| might be| may be| can be| could be)? (?:a )?(?:good|great|helpful|wise|best|useful) "
    r"(?:idea )?to\b",
    # "Establishing a routine can help…", "Packing a day early makes it easier…".
    r"^(?:\w+ing)\b[^.!?]*\b(?:can|may|might|often|usually|also|will)?\s*"
    r"(?:help|helps|make it easier|makes it easier|is a (?:good|helpful|simple|easy|gentle|great|practical) way|"
    r"is often the easiest way|can make [^.!?]* (?:easier|less|more))\b",
    # "A short walk after lunch is a good way to…", "Local parks are often wonderful places…".
    r"\b(?:is|are|can be) (?:often |usually |also )?(?:a |an )?(?:good|great|wonderful|helpful|pleasant|easy|"
    r"simple) (?:way|place|places|option|choice) to (?:start|feel|get|begin|stay|ease|unwind|relax|walk)\b",
    r"\bare often (?:wonderful|good|great|lovely) places\b",
    r"\bcan be a (?:pleasant|good|gentle|simple) way to start\b",
    # "Plenty of rest and warm drinks usually help", "Gentle stretching… can help loosen…".
    r"\b(?:usually|often|can|may) help(?:s)? (?:with|loosen|ease|relieve|reduce|you|to)\b",
    r"\bmany (?:people|beginners) find (?:it )?(?:helpful|useful|success)\b",
    r"\baiming for\b|\bis an easy way to start\b",
]
_ADVICE = re.compile("|".join(f"(?:{p})" for p in _PATTERNS), re.IGNORECASE)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_BREAK.split(text) if s and s.strip()]


def is_advice(sentence: str) -> bool:
    """Whether one sentence is advice (support and safety lines are not)."""
    s = sentence.strip().replace("’", "'")
    if not s or s.endswith("?"):
        return False  # an offer or a question, not advice itself
    if SUPPORT.search(s):
        return False
    if _CONVERSATION.search(s) and not _ADVICE.search(_CONVERSATION.sub("", s)):
        return False
    return bool(_ADVICE.search(s))


def advice_sentences(text: str) -> list[str]:
    return [s for s in sentences(text) if is_advice(s)]
