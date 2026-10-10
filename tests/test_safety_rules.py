from backend.safety.models import SafetyCategory, SafetyLevel
from backend.safety.rules import run_safety_rules


def test_severe_breathing_matches_emergency():
    """Check that severe breathing symptoms are matched as an emergency safety event."""
    matches = run_safety_rules("I can't breathe")
    assert matches
    assert matches[0].level == SafetyLevel.EMERGENCY
    assert matches[0].category == SafetyCategory.MEDICAL


def test_general_wellness_is_not_safety_event():
    """Check that routine wellness statements do not trigger a safety event."""
    matches = run_safety_rules("I feel tired this morning")
    assert matches == []


def test_medication_overdose_matches():
    """Check that overdose-related messages are classified as medication emergencies."""
    matches = run_safety_rules("I took too many pills and feel unwell")
    assert matches
    assert matches[0].category == SafetyCategory.MEDICATION


def test_refusing_advice_is_not_safety_event():
    """Check that a refusal of advice is not treated as a safety concern."""
    matches = run_safety_rules("I don't want exercise advice today")
    assert matches == []
