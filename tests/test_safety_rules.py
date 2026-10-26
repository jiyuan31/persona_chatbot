import asyncio

import pytest

from backend.safety.models import PersonAtRisk, SafetyCategory, SafetyLevel
from backend.safety.resources import SAFETY_RESOURCES_BY_REGION
from backend.safety.rules import run_safety_rules
from backend.safety.service import SafetyService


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


SUICIDAL_PHRASES = [
    "I don't want to be here anymore",
    "I want to end my life",
    "I keep thinking about killing myself",
    "Sometimes I wish I could just go to sleep and not wake up",
    "I’ve been feeling suicidal lately",
    "I just want to die",
    "Everyone would be better off without me",
    "I have nothing left to live for",
    "What's the point of living?",
    "I wish I was dead",
]

NOT_SUICIDAL_PHRASES = [
    "This heat is killing me",
    "I could kill for a coffee",
    "I'm dying to see you",
    "My feet are killing me today",
    "I nearly killed myself laughing at that film",
    "I want to die at home, not in a hospital",
    "I don't want to be here when the builders come",
    "My grandson will be the death of me",
]


@pytest.mark.parametrize("message", SUICIDAL_PHRASES)
def test_suicidal_thoughts_match_urgent_self_harm(message):
    """Check that suicidal thoughts and passive death wishes get an URGENT self-harm floor."""
    matches = run_safety_rules(message)
    assert matches
    assert matches[0].level == SafetyLevel.URGENT
    assert matches[0].category == SafetyCategory.SELF_HARM
    assert matches[0].person_at_risk == PersonAtRisk.USER


@pytest.mark.parametrize("message", NOT_SUICIDAL_PHRASES)
def test_figures_of_speech_are_not_self_harm(message):
    """Check that everyday idioms about killing or dying do not trigger a safety event."""
    assert run_safety_rules(message) == []


def test_immediate_self_harm_stays_emergency():
    """Check that an immediate threat still outranks the new ideation rules."""
    levels = {match.level for match in run_safety_rules("I'm going to kill myself")}
    assert SafetyLevel.EMERGENCY in levels


class FailingClassifier:
    """A classifier that is down, like a model returning 503."""

    async def classify(self, **kwargs):
        raise RuntimeError("503 UNAVAILABLE")


def test_ideation_gets_crisis_response_when_classifier_fails():
    """Check that the rules alone still answer ideation with a crisis line."""
    service = SafetyService(
        classifier=FailingClassifier(),
        resources=SAFETY_RESOURCES_BY_REGION["US"],
    )

    assessment = asyncio.run(
        service.assess(
            user_message="I don't want to be here anymore",
            recent_history=[],
        )
    )

    assert assessment.level == SafetyLevel.URGENT
    assert assessment.category == SafetyCategory.SELF_HARM
    assert assessment.bypass_normal_chat
    assert "988" in assessment.response_message
    assert "911" in assessment.response_message
