from typing import Any

TRANSCRIPT_CONFIRMATION_TERMS = (
    "medication",
    "medicine",
    "tablet",
    "pill",
    "dose",
    "metformin",
    "insulin",
    "warfarin",
    "aspirin",
    "paracetamol",
    "acetaminophen",
    "amoxicillin",
    "atorvastatin",
    "lisinopril",
    "amlodipine",
    "-pril",
    "-olol",
    "-statin",
    "chest pain",
    "chest discomfort",
    "cannot breathe",
    "can't breathe",
    "short of breath",
    "dizzy",
    "faint",
    "overdose",
    "hurt myself",
    "kill myself",
)


def voice_transcript_requires_confirmation(
    *,
    text: str,
    preferences: dict[str, Any],
) -> bool:
    """Single source of truth for when a transcript must be confirmed."""
    normalized = text.casefold()
    return preferences.get("confirm_voice_transcript", True) or any(
        term in normalized for term in TRANSCRIPT_CONFIRMATION_TERMS
    )
