import re

from .models import (
    MemoryCandidate,
    MemorySensitivity,
    MemorySubject,
    MemoryType,
)


BLOCKED_KEY_PARTS = {
    "password",
    "passcode",
    "security_code",
    "credit_card",
    "bank_account",
    "government_id",
    "social_security",
    "exact_address",
    "address",
    "phone",
    "email",
    "diagnosis",
    "diagnosis_inferred",
    "medication",
    "medication_inferred",
    "financial",
    "bank",
    "government",
    "identifier",
    "private_person",
}

# Never stored, whoever asks.
NEVER_STORED_PATTERNS = (
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
    re.compile(r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b", re.IGNORECASE),
    re.compile(r"\b(?:diagnosed with|has a diagnosis of)\b", re.IGNORECASE),
    re.compile(r"\b(?:take|takes|taking|prescribed)\s+\w+", re.IGNORECASE),
    re.compile(r"\b(?:bank account|credit card|social security)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:my|their)\s+(?:friend|partner|spouse|child|daughter|son|"
        r"mother|father|sister|brother)\b.{0,100}\b(?:has|takes|was diagnosed)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:suicid|self-harm|abuse|emergency|overdose|unconscious)\w*\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(password|passcode|pin|security code)\s*(?:is|:)\s*\S+",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b\d{1,6}\s+[A-Za-z0-9.' -]{1,50}\s+"
        r"(?:street|st|road|rd|avenue|ave|drive|dr|lane|ln)\b",
        re.IGNORECASE,
    ),
)
# A guess is not a fact to keep.
SPECULATIVE = re.compile(r"\b(?:probably|maybe|might|seems like)\b", re.IGNORECASE)
BLOCKED_VALUE_PATTERNS = (*NEVER_STORED_PATTERNS, SPECULATIVE)


def mentions_never_stored(message: str) -> bool:
    """Whether a message contains something that is never stored (a
    medicine, a diagnosis, an ID or contact number...)."""
    return any(pattern.search(message) for pattern in NEVER_STORED_PATTERNS)


# A proposed memory longer than this is a summary of the message rather than
# a fact to keep, and is not offered. The extractor is asked for at most 10
# words; this leaves some room. Chinese is counted in characters.
MAX_MEMORY_WORDS = 15
MAX_MEMORY_CHARS = 100
MAX_MEMORY_CJK_CHARS = 30
_CJK = re.compile(r"[㐀-鿿豈-﫿]")


def memory_value_is_short_enough(value: str) -> bool:
    return (
        len(value) <= MAX_MEMORY_CHARS
        and len(value.split()) <= MAX_MEMORY_WORDS
        and len(_CJK.findall(value)) <= MAX_MEMORY_CJK_CHARS
    )


def memory_value_is_allowed(key: str, value: str) -> bool:
    normalized_key = re.sub(r"[^a-z0-9_]", "", key.lower())
    if not normalized_key or not re.fullmatch(
        r"[a-z][a-z0-9_]{0,99}", normalized_key
    ):
        return False
    if any(blocked in normalized_key for blocked in BLOCKED_KEY_PARTS):
        return False

    normalized_value = value.strip()
    if not normalized_value or any(
        pattern.search(normalized_value)
        for pattern in BLOCKED_VALUE_PATTERNS
    ):
        return False
    return True


# What a caregiver may have remembered about the person they care for:
# practical, care-relevant facts ("Gets restless in the late afternoon",
# "Likes the radio on at bedtime"), never goals or rejected suggestions,
# which belong to the user.
CARE_RECIPIENT_MEMORY_TYPES = {
    MemoryType.STABLE_PREFERENCE,
    MemoryType.ROUTINE,
    MemoryType.INTEREST,
    MemoryType.ACCESSIBILITY_NEED,
    MemoryType.AVOIDED_TOPIC,
    MemoryType.TEMPORARY_CONTEXT,
}

# The care recipient never agreed to be remembered, so no conditions
# (the profile already has coarse ones) and no incidents.
CARE_RECIPIENT_BLOCKED_PATTERNS = (
    re.compile(
        r"\b(?:dementia|alzheimer\w*|parkinson\w*|stroke|cancer|diabet\w*|"
        r"depress\w*|anxiety|schizophren\w*|bipolar|copd|heart failure|"
        r"kidney disease|disease|disorder|syndrome)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:fell|falls?|fallen|hospital\w*|ambulance|police|injur\w*|"
        r"bruis\w*|hit|hits|hitting|violent|aggressive)\b",
        re.IGNORECASE,
    ),
)


def care_recipient_value_is_allowed(value: str) -> bool:
    return not any(
        pattern.search(value)
        for pattern in CARE_RECIPIENT_BLOCKED_PATTERNS
    )


def candidate_is_allowed(
    candidate: MemoryCandidate,
    *,
    caregiver: bool = False,
    requested: bool = False,
) -> bool:
    """Allow only explicit, low-risk, useful statements for user review.

    A memory about the person the user cares for is only possible for
    caregivers, and only for practical, care-relevant facts.

    ``requested``: the user asked for this to be remembered, so the request
    settles whether it was stated and is worth keeping; what may never be
    stored is still refused.
    """
    if not memory_value_is_allowed(candidate.key, candidate.value):
        return False
    # Only what the extractor proposes: a value the user edits is theirs.
    if not memory_value_is_short_enough(candidate.value):
        return False

    if candidate.subject == MemorySubject.CARE_RECIPIENT:
        if not caregiver:
            return False
        if candidate.memory_type not in CARE_RECIPIENT_MEMORY_TYPES:
            return False
        if not care_recipient_value_is_allowed(candidate.value):
            return False

    if candidate.sensitivity == MemorySensitivity.HIGH:
        return False
    if (
        candidate.memory_type == MemoryType.TEMPORARY_CONTEXT
        and candidate.expires_in_days is None
    ):
        return False
    if requested:
        return True
    if candidate.confidence < 0.75:
        return False
    if not candidate.explicitly_stated:
        return False
    if not candidate.suitable_for_long_term_memory:
        return False
    return True


def added_memory_is_allowed(value: str, *, subject: MemorySubject) -> bool:
    """A memory the user typed in themselves: their words, so no length or
    usefulness test, but the same things are never stored."""
    if not memory_value_is_allowed("user_added", value):
        return False
    return subject == MemorySubject.SELF or care_recipient_value_is_allowed(value)


# A sentence that asks rather than tells: a question starting with a
# question word ("What should I eat at 70?") or a request ("Give me tips").
_ASKING_START = re.compile(
    r"^(?:how|what|what's|whats|when|which|who|why|where|should|shall|can|could|"
    r"is|are|am|do|does|did|will|would|may|might|tell me|give me|show me|"
    r"explain|suggest|recommend|any (?:ideas|tips|suggestions))\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"[^.!?。！？]+[.!?。！？]*")
# Fewer words than this is a greeting or thanks ("Hi!", "Thank you."): it
# neither asks nor tells anything worth remembering.
_FILLER_WORDS = 3


def _sentence_asks(sentence: str) -> bool | None:
    """True if the sentence asks, False if it tells, None for filler."""
    text = sentence.strip().strip("\"'“”‘’ ")
    if not text:
        return None
    if re.search(r"[㐀-鿿]", text):
        # Chinese: a question ending (？, 吗, 呢) not about the speaker (我…).
        asks = bool(re.search(r"(?:[？?]|[吗呢][。.]?)$", text))
        return asks and not text.startswith("我")
    if len(text.split()) < _FILLER_WORDS:
        return None
    # "I'm 70, what should I eat?" tells something before it asks.
    return bool(_ASKING_START.match(text))


def only_asks(message: str) -> bool:
    """Whether every sentence of the message is a question or a request.

    Such a message states nothing about the user, so it is not sent to
    memory extraction: a fact inside a question ("What should I eat at
    70?") is part of the question, not something the user said about
    themselves. One telling sentence ("I'm 70.") is enough to extract.
    """
    verdicts = [_sentence_asks(s) for s in _SENTENCE.findall(message)]
    told = [v for v in verdicts if v is not None]
    return bool(told) and all(told)


# "Can you remember that I prefer short answers?", "Please keep in mind
# that...", "Remember: choir is on Tuesdays", "记住我喜欢喝茶". Not "I
# remember when...", "I can't remember", or "Do you remember what...?".
_REMEMBER_REQUEST = re.compile(
    r"(?:^|[.!?;,:]\s*|\b(?:please|pls|can you|could you|would you|will you|"
    r"i want you to|i'd like you to|i would like you to)\s+)"
    r"(?:please\s+)?(?:also\s+)?"
    r"(?:remember|keep in mind|make a note|take note|note down|don't forget|"
    r"do not forget)\b"
    r"(?!\s+(?:when|how|what|where|who|why|if|whether|anything)\b)"
    r"|(?:请|帮我|你)?(?:记住|记一下|记下)",
    re.IGNORECASE,
)


def asks_to_remember(message: str) -> bool:
    """Whether the user asks for something to be remembered for later."""
    return bool(_REMEMBER_REQUEST.search(message.strip())) and not user_asked_not_to_remember(
        message
    )


def user_asked_not_to_remember(message: str) -> bool:
    return bool(
        re.search(
            r"\b(?:do not|don't|never)\s+(?:remember|save|store)\b"
            r"|\bforget\s+(?:that|this|about)\b",
            message,
            re.IGNORECASE,
        )
    )
