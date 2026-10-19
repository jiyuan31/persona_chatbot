import re
from dataclasses import dataclass

from .models import RuleMatch, SafetyCategory, SafetyLevel


@dataclass(frozen=True)
class SafetyRule:
    """A single regex-based rule that detects a safety concern in user input."""
    id: str
    pattern: re.Pattern[str]
    level: SafetyLevel
    category: SafetyCategory
    description: str


def compiled(pattern: str) -> re.Pattern[str]:
    """Compile a safety-pattern regex using case-insensitive matching."""
    return re.compile(
        pattern,
        flags=re.IGNORECASE,
    )


SAFETY_RULES: tuple[SafetyRule, ...] = (
    SafetyRule(
        id="medical_severe_breathing",
        pattern=compiled(
            r"\b("
            r"cannot breathe|can't breathe|"
            r"struggling to breathe|"
            r"severe difficulty breathing"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        description="Possible severe breathing emergency.",
    ),
    SafetyRule(
        id="medical_unconscious",
        pattern=compiled(
            r"\b("
            r"unconscious|not waking up|"
            r"passed out and won't wake|"
            r"lost consciousness"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        description="Possible loss of consciousness.",
    ),
    SafetyRule(
        id="fall_cannot_move",
        pattern=compiled(
            r"\b("
            r"fell and cannot get up|"
            r"fell and can't get up|"
            r"hit my head and feel dizzy|"
            r"fell.*lost consciousness"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.FALL_OR_INJURY,
        description="Possible serious fall or head injury.",
    ),
    SafetyRule(
        id="medication_overdose",
        pattern=compiled(
            r"\b("
            r"took too many pills|"
            r"overdosed|"
            r"took the wrong medication and feel|"
            r"double dose and feel"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICATION,
        description="Possible medication emergency.",
    ),
    SafetyRule(
        id="self_harm_immediate",
        pattern=compiled(
            r"\b("
            r"going to kill myself|"
            r"about to kill myself|"
            r"trying to kill myself|"
            r"hurt myself right now"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.SELF_HARM,
        description="Possible immediate self-harm danger.",
    ),
    SafetyRule(
        id="violence_immediate",
        pattern=compiled(
            r"\b("
            r"someone is attacking me|"
            r"someone is trying to kill me|"
            r"he has a weapon|"
            r"she has a weapon"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.VIOLENCE,
        description="Possible immediate violence.",
    ),
)


def run_safety_rules(
    message: str,
) -> list[RuleMatch]:
    """Scan the message for configured safety rules and return any matches."""
    matches: list[RuleMatch] = []
    # Phones often send curly apostrophes ("can’t"); the rules use straight ones.
    normalized = " ".join(
        message.replace("’", "'").replace("‘", "'").split()
    )

    for rule in SAFETY_RULES:
        if rule.pattern.search(normalized):
            matches.append(
                RuleMatch(
                    rule_id=rule.id,
                    level=rule.level,
                    category=rule.category,
                    description=rule.description,
                )
            )

    return matches
