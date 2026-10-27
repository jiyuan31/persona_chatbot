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

BLOCKED_VALUE_PATTERNS = (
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
    re.compile(r"\b(?:probably|maybe|might|seems like)\b", re.IGNORECASE),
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
) -> bool:
    """Allow only explicit, low-risk, useful statements for user review.

    A memory about the person the user cares for is only possible for
    caregivers, and only for practical, care-relevant facts.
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
    if candidate.confidence < 0.75:
        return False
    if not candidate.explicitly_stated:
        return False
    if not candidate.suitable_for_long_term_memory:
        return False
    if (
        candidate.memory_type == MemoryType.TEMPORARY_CONTEXT
        and candidate.expires_in_days is None
    ):
        return False
    return True


def user_asked_not_to_remember(message: str) -> bool:
    return bool(
        re.search(
            r"\b(?:do not|don't|never)\s+(?:remember|save|store)\b"
            r"|\bforget\s+(?:that|this|about)\b",
            message,
            re.IGNORECASE,
        )
    )
