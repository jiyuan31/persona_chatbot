"""Caregiver mode, phase 5: caregiving sources, and the user's country."""

import asyncio

from backend.gmmar.models import HealthTopic
from backend.knowledge.policy import (
    HEALTH_TOPIC_KEYWORDS,
    KnowledgeNeed,
    add_care_recipient_context,
    build_query_plan,
)
from backend.safety.models import SafetyClassification
from backend.safety.resources import SAFETY_RESOURCES_BY_REGION
from backend.safety.service import SafetyService
from backend.user_profile.country import knowledge_locale_for, safety_region_for


def keyword_topics(message):
    return build_query_plan(user_message=message, locale="en-US").topics


# --- caregiving topic -------------------------------------------------------------

def test_caregiving_is_a_knowledge_topic_the_analyzer_can_choose():
    assert "caregiving" in HEALTH_TOPIC_KEYWORDS
    assert HealthTopic.CAREGIVING.value == "caregiving"
    assert {topic.value for topic in HealthTopic} == set(HEALTH_TOPIC_KEYWORDS)


def test_analyzer_topic_caregiving_plans_a_search():
    plan = build_query_plan(
        user_message="Mum keeps getting up at night and trying to go out.",
        locale="en-US",
        analysis_topics=["caregiving"],
        analysis_query="dementia wandering at night caregiver tips",
    )
    assert plan.need == KnowledgeNeed.WELLNESS_GUIDANCE
    assert plan.topics == ["caregiving"]
    assert plan.search_query == "dementia wandering at night caregiver tips"


def test_care_recipient_context_adds_caregiving_and_the_condition():
    plan = build_query_plan(
        user_message="How can I help her sleep?",
        locale="en-US",
        analysis_topics=["sleep", "nutrition", "hydration"],
        analysis_query="dementia sleep tips",
    )
    plan = add_care_recipient_context(
        plan, care_recipient_conditions=["dementia_or_memory", "mobility", "other"],
    )
    # At most three topics, caregiving kept; a condition already in the
    # query is not added twice; needs with no search terms add nothing.
    assert plan.topics == ["sleep", "nutrition", "caregiving"]
    assert plan.search_query == "dementia sleep tips Alzheimer's falls moving around"


def test_care_recipient_context_leaves_non_health_turns_alone():
    plan = build_query_plan(
        user_message="Thanks, that helps",
        locale="en-US",
        analysis_topics=[],
    )
    assert add_care_recipient_context(
        plan, care_recipient_conditions=["dementia_or_memory"],
    ) == plan


def test_keyword_fallback_finds_caregiving_questions():
    for message in (
        "I need a break from caregiving",
        "Is there respite care near me?",
        "Dad has dementia and gets confused",
        "My wife wandered off yesterday",
        "Are there adult day programs?",
    ):
        assert "caregiving" in keyword_topics(message), message


def test_keyword_fallback_ignores_lookalikes():
    for message in (
        "I wandered around the market",
        "I care about my garden",
        "We had a nice day out",
    ):
        assert "caregiving" not in keyword_topics(message), message


# --- country ------------------------------------------------------------------------

def test_country_picks_the_knowledge_locale():
    assert knowledge_locale_for({"country": "united_states"}, "en-SG") == "en-US"
    # Only the United States has its own settings for now.
    assert knowledge_locale_for({"country": "other", "country_other": "sg"}, "en-US") == "en-US"
    assert knowledge_locale_for({"country": "other"}, "en-US") == "en-US"
    assert knowledge_locale_for({"country": "prefer_not_to_say"}, "en-SG") == "en-SG"
    assert knowledge_locale_for(None, "en-SG") == "en-SG"


def test_country_picks_the_safety_region():
    assert safety_region_for({"country": "united_states"}, "default") == "US"
    assert safety_region_for({"country": "other", "country_other": "sg"}, "default") == "default"
    assert safety_region_for({"country": "other"}, "default") == "default"
    assert safety_region_for(None, "US") == "US"


class MissingClassifier:
    async def classify(self, **_):
        return SafetyClassification(concise_reason="Model missed it.")


def emergency_reply(region):
    service = SafetyService(
        classifier=MissingClassifier(),
        resources=SAFETY_RESOURCES_BY_REGION["default"],
    )
    assessment = asyncio.run(
        service.assess(
            user_message="I can't breathe and my chest hurts",
            recent_history=[],
            resources=SAFETY_RESOURCES_BY_REGION[region],
        )
    )
    return assessment.response_message


def test_emergency_replies_give_the_users_own_numbers():
    assert "911" in emergency_reply("US")
    singapore = emergency_reply("SG")
    assert "995" in singapore and "911" not in singapore
    default = emergency_reply("default")
    assert "911" not in default and "995" not in default


def test_regional_crisis_lines():
    assert SAFETY_RESOURCES_BY_REGION["US"].crisis_support_number == "988"
    assert SAFETY_RESOURCES_BY_REGION["SG"].crisis_support_number == "1767"
