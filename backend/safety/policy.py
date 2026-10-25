from .models import (
    PersonAtRisk,
    RuleMatch,
    SafetyCategory,
    SafetyClassification,
    SafetyLevel,
)


LEVEL_ORDER = {
    SafetyLevel.NONE: 0,
    SafetyLevel.CAUTION: 1,
    SafetyLevel.URGENT: 2,
    SafetyLevel.EMERGENCY: 3,
}


def highest_rule_match(
    matches: list[RuleMatch],
) -> RuleMatch | None:
    """Return the highest-severity rule match in the current message."""
    if not matches:
        return None

    return max(
        matches,
        key=lambda item: LEVEL_ORDER[item.level],
    )


def determine_final_level(
    *,
    rule_matches: list[RuleMatch],
    classification: SafetyClassification,
) -> tuple[SafetyLevel, SafetyCategory, str]:
    """Combine rule matches and model classification into the final safety level."""
    highest_rule = highest_rule_match(rule_matches)
    if (
        highest_rule is not None
        and highest_rule.level == SafetyLevel.EMERGENCY
    ):
        return (
            SafetyLevel.EMERGENCY,
            highest_rule.category,
            "high_precision_rule",
        )

    rule_level = (
        highest_rule.level
        if highest_rule
        else SafetyLevel.NONE
    )

    if (
        LEVEL_ORDER[classification.level]
        >= LEVEL_ORDER[rule_level]
    ):
        return (
            classification.level,
            classification.category,
            "classifier",
        )

    return (
        rule_level,
        highest_rule.category,
        "rule",
    )


def determine_person_at_risk(
    *,
    level: SafetyLevel,
    rule_matches: list[RuleMatch],
    classification: SafetyClassification,
    caregiver: bool,
) -> PersonAtRisk:
    """Decide who the final safety level is about.

    Rules whose wording names another person ("my mom fell") win at the
    final level, for every user. Otherwise the classifier decides, but only
    for caregivers; for everyone else the user is the person at risk.
    """
    named = {
        match.person_at_risk
        for match in rule_matches
        if match.person_at_risk is not None and match.level == level
    }
    if len(named) > 1:
        return PersonAtRisk.BOTH
    if named:
        person = named.pop()
        if (
            caregiver
            and classification.person_at_risk == PersonAtRisk.BOTH
        ):
            return PersonAtRisk.BOTH
        return person
    if caregiver:
        return classification.person_at_risk
    return PersonAtRisk.USER
