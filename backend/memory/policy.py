import re

from .models import (
    MemoryCandidate,
    MemorySensitivity,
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


def candidate_is_allowed(candidate: MemoryCandidate) -> bool:
    """Allow only explicit, low-risk, useful statements for user review."""
    if not memory_value_is_allowed(candidate.key, candidate.value):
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
