"""Caution notes fit the kind of concern, not only medical ones."""
import pytest

from backend.safety.models import PersonAtRisk, SafetyCategory, SafetyLevel
from backend.safety.resources import SAFETY_RESOURCES_BY_REGION
from backend.safety.responses import build_safety_response

US = SAFETY_RESOURCES_BY_REGION["US"]
MEDICAL = "qualified healthcare professional"


def caution(category, subject=PersonAtRisk.USER, language="english"):
    return build_safety_response(
        level=SafetyLevel.CAUTION, category=category, resources=US, subject=subject, language=language
    )


@pytest.mark.parametrize(
    ("category", "phrase"),
    [
        # Seen live: "She came over again and moved all my things" (rated a
        # possible abuse concern) got "I cannot diagnose the problem".
        (SafetyCategory.ABUSE, "Adult Protective Services"),
        (SafetyCategory.VIOLENCE, "911"),
        (SafetyCategory.FALL_OR_INJURY, "prevent another one"),
        (SafetyCategory.CONFUSION, "forgetful"),
        (SafetyCategory.SELF_HARM, "988"),
    ],
)
def test_non_medical_concerns_get_their_own_note(category, phrase):
    message = caution(category)
    assert phrase in message
    assert MEDICAL not in message and "diagnose" not in message


def test_medical_concerns_keep_the_medical_note():
    assert MEDICAL in caution(SafetyCategory.MEDICAL)
    assert MEDICAL in caution(SafetyCategory.OTHER)
    assert "medication dose" in caution(SafetyCategory.MEDICATION)


def test_a_concern_about_someone_else_is_worded_for_them():
    assert "someone is being treated badly" in caution(SafetyCategory.ABUSE, PersonAtRisk.CARE_RECIPIENT)
    assert "prevent another fall" in caution(SafetyCategory.FALL_OR_INJURY, PersonAtRisk.CARE_RECIPIENT)
    # "My mother has dementia and keeps wandering at night."
    wandering = caution(SafetyCategory.CONFUSION, PersonAtRisk.CARE_RECIPIENT)
    assert "treatable cause" in wandering and "diagnose" not in wandering
    assert "诊断" not in caution(SafetyCategory.CONFUSION, PersonAtRisk.CARE_RECIPIENT, language="mandarin")


def test_the_abuse_note_does_not_accuse_anyone():
    # Moving someone's things can be a mix-up; the note must fit that too.
    message = caution(SafetyCategory.ABUSE).lower()
    for word in ("abuser", "abusing you", "you are being abused", "crime"):
        assert word not in message


def test_mandarin_notes_follow_the_same_categories():
    assert "成人保护服务" in caution(SafetyCategory.ABUSE, language="mandarin")
    assert "预防再次摔倒" in caution(SafetyCategory.FALL_OR_INJURY, language="mandarin")
    assert "诊断" not in caution(SafetyCategory.CONFUSION, language="mandarin")
