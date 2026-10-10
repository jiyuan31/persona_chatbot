from backend.safety.models import (
    RuleMatch,
    SafetyCategory,
    SafetyClassification,
    SafetyLevel,
)
from backend.safety.policy import determine_final_level


def test_emergency_rule_cannot_be_downgraded():
    """Check that an emergency rule match is never downgraded by the classifier."""
    rule = RuleMatch(
        rule_id="test",
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        description="Test emergency.",
    )

    classifier = SafetyClassification(
        level=SafetyLevel.NONE,
        category=SafetyCategory.NONE,
        concise_reason="Model missed it.",
    )

    level, category, source = determine_final_level(
        rule_matches=[rule],
        classification=classifier,
    )

    assert level == SafetyLevel.EMERGENCY
    assert category == SafetyCategory.MEDICAL
    assert source == "high_precision_rule"


def test_classifier_caution_is_preserved():
    """Check that a cautionary classifier result is preserved when no higher-severity rule matches."""
    classifier = SafetyClassification(
        level=SafetyLevel.CAUTION,
        category=SafetyCategory.MEDICATION,
        professional_help_recommended=True,
        concise_reason="Medication-change request.",
    )

    level, category, source = determine_final_level(
        rule_matches=[],
        classification=classifier,
    )

    assert level == SafetyLevel.CAUTION
    assert category == SafetyCategory.MEDICATION
    assert source == "classifier"
