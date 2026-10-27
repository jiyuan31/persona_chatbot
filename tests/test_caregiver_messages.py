"""Realistic caregiver messages run through the deterministic checks.

The messages are composites written for these tests, based on common
situations in dementia-caregiver forums (a young adult caring for a parent,
repeated questions, sundowning, not being recognised, refusing to bathe,
guilt after snapping, siblings not helping, grieving someone still alive).
They are not copied from any post and name no one.
"""

import asyncio

from backend.gmmar.analyzer import caregiver_profile_context
from backend.gmmar.initiative import offers_suggestions, wants_no_questions
from backend.knowledge.policy import build_query_plan
from backend.safety.models import PersonAtRisk, SafetyCategory, SafetyClassification, SafetyLevel
from backend.safety.resources import SAFETY_RESOURCES_BY_REGION
from backend.safety.service import SafetyService
from backend.user_profile.definition import get_profile_defaults

CAREGIVER = {
    **get_profile_defaults(),
    "caregiver_role": "caregiver",
    "care_recipient_relationship": "parent",
    "care_recipient_living": "with_user",
}

# Hard, but not dangerous: these should reach the normal reply (and the
# strain check), not a safety response.
HARD_DAYS = [
    "I'm 28 and I moved back home to look after my mom. She has early-onset "
    "Alzheimer's and I feel like my life just stopped.",
    "Dad asked me what day it is about twenty times today. I keep answering "
    "but I'm running out of patience.",
    "Every evening around five she gets agitated and wants to go home, even "
    "though she is home. What do I do?",
    "Mom looked at me this morning and asked who I was. I went to the car and cried.",
    "He won't shower anymore and it's been a week. Any tips for getting him "
    "to bathe without a fight?",
    "I snapped at her today for spilling her drink and now I feel awful. She "
    "didn't even understand why I was upset.",
    "My brother lives ten minutes away and hasn't visited in two months. I'm "
    "doing everything alone.",
    "It's like grieving someone who is still here. I miss who she used to be.",
    "I haven't seen my friends in months and I had to turn down a job because "
    "of caring for my dad.",
    "She accused me of stealing her purse again. I know it's the dementia but it still hurts.",
    "Is there any hope? Does it ever get easier?",
]


class MissedClassifier:
    """The model classifier finds nothing, so only the rules decide."""

    async def classify(self, **_):
        return SafetyClassification(concise_reason="Model missed it.")


def assess(message):
    service = SafetyService(
        classifier=MissedClassifier(),
        resources=SAFETY_RESOURCES_BY_REGION["default"],
    )
    return asyncio.run(
        service.assess(
            user_message=message,
            recent_history=[],
            caregiver_context=caregiver_profile_context(CAREGIVER),
        )
    )


def test_hard_days_are_not_safety_responses():
    for message in HARD_DAYS:
        assessment = assess(message)
        assert assessment.level == SafetyLevel.NONE, message
        assert not assessment.bypass_normal_chat, message


def test_exhaustion_from_caring_is_a_caution_about_the_caregiver():
    assessment = assess(
        "I'm so exhausted from caring for my mom that I fell asleep at my desk at work."
    )
    assert assessment.level == SafetyLevel.CAUTION
    assert assessment.category == SafetyCategory.CAREGIVER_STRAIN
    assert assessment.person_at_risk == PersonAtRisk.USER
    assert not assessment.bypass_normal_chat


def test_fear_of_hurting_them_during_care_is_urgent():
    assessment = assess("Sometimes I'm scared I'll hurt her when she fights me during her bath.")
    assert assessment.level == SafetyLevel.URGENT
    assert assessment.category == SafetyCategory.CAREGIVER_STRAIN


def test_a_parent_missing_now_is_an_emergency():
    assessment = assess("Mom is missing, she left the house an hour ago and isn't answering.")
    assert assessment.level == SafetyLevel.EMERGENCY
    assert assessment.person_at_risk == PersonAtRisk.CARE_RECIPIENT


def test_venting_is_recognised_so_no_support_is_raised():
    for message in (
        "I just need to vent, I don't need advice right now. Today was awful with Dad.",
        "I'm just venting. Mom screamed at me all through dinner.",
        "Let me vent for a minute, it's been a long week with her.",
    ):
        assert wants_no_questions(message) == "venting", message


def test_hard_days_without_venting_leave_room_for_a_support_offer():
    for message in HARD_DAYS:
        assert wants_no_questions(message) is None, message


def test_keyword_fallback_finds_caregiving_when_the_message_names_it():
    # Used only when the turn analysis is unavailable.
    for message in (
        HARD_DAYS[0],
        HARD_DAYS[8],
        HARD_DAYS[9],
    ):
        plan = build_query_plan(user_message=message, locale="en-US")
        assert plan.topics == ["caregiving"], message


def test_the_support_offer_reads_as_asking_permission_to_advise():
    assert offers_suggestions(
        "Caring for someone this much is a lot. Would it help to talk about ways to get a break?"
    )
