"""The fixed safety messages in Mandarin, and how their language is chosen."""
import asyncio
import re

import pytest

from backend.safety.models import PersonAtRisk, SafetyCategory, SafetyClassification, SafetyLevel
from backend.safety.resources import SAFETY_RESOURCES_BY_REGION
from backend.safety.responses import build_safety_response, safety_language
from backend.safety.service import SafetyService

LEVELS = [SafetyLevel.CAUTION, SafetyLevel.URGENT, SafetyLevel.EMERGENCY]
# Proper names kept in English inside the Mandarin labels.
NAMES = re.compile(r"SCDF|Samaritans of Singapore")


def every_message(language):
    for level in LEVELS:
        for category in SafetyCategory:
            for subject in PersonAtRisk:
                for pronoun in ("her", "him", "them"):
                    for user_can_act in (None, False):
                        for region, resources in SAFETY_RESOURCES_BY_REGION.items():
                            key = (level, category, subject, pronoun, user_can_act, region)
                            yield key, build_safety_response(
                                level=level,
                                category=category,
                                resources=resources,
                                subject=subject,
                                pronoun=pronoun,
                                user_can_act=user_can_act,
                                language=language,
                            )


def test_every_mandarin_message_is_in_mandarin():
    for key, message in every_message("mandarin"):
        assert not re.search(r"[A-Za-z]{2,}", NAMES.sub("", message)), (key, message)


def test_mandarin_messages_give_the_same_numbers_as_english():
    english = dict(every_message("english"))
    for key, message in every_message("mandarin"):
        assert re.findall(r"\d+", message) == re.findall(r"\d+", english[key]), key


def test_a_mandarin_crisis_message_names_the_local_lines():
    message = build_safety_response(
        level=SafetyLevel.URGENT,
        category=SafetyCategory.SELF_HARM,
        resources=SAFETY_RESOURCES_BY_REGION["SG"],
        language="mandarin",
    )
    assert "新加坡援人协会" in message and "1767" in message
    assert message.endswith("如果您不在新加坡，请改为拨打当地的紧急电话。")


def test_the_care_recipient_is_named_with_the_right_pronoun():
    message = build_safety_response(
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.FALL_OR_INJURY,
        resources=SAFETY_RESOURCES_BY_REGION["US"],
        subject=PersonAtRisk.CARE_RECIPIENT,
        pronoun="her",
        language="mandarin",
    )
    assert "请陪着她" in message and "911" in message


@pytest.mark.parametrize(
    ("profile_language", "message", "expected"),
    [
        # The profile decides, as for every reply.
        ("mandarin", "我不想活了", "mandarin"),
        ("english", "我不想活了", "english"),
        ("mandarin", "I can't breathe", "mandarin"),
        ("mandarin", "kms", "mandarin"),
        ("english", "...", "english"),
        # No profile language (games): the message's script decides.
        (None, "我不想活了", "mandarin"),
        (None, "我摔倒了 help", "mandarin"),
        (None, "I can't breathe", "english"),
        (None, "I feel 很难过 today, really bad", "english"),
        (None, "...", "english"),
    ],
)
def test_safety_language(profile_language, message, expected):
    assert safety_language(profile_language, message) == expected


class Classifier:
    async def classify(self, **_):
        return SafetyClassification(level=SafetyLevel.URGENT, category=SafetyCategory.SELF_HARM, concise_reason="x")


@pytest.mark.parametrize(
    ("message", "profile_language", "phrase"),
    [
        ("我觉得活着没意思", None, "谢谢您告诉我"),
        ("Everything feels pointless", "mandarin", "谢谢您告诉我"),
        ("我觉得活着没意思", "english", "Thank you for telling me"),
        ("……", "mandarin", "谢谢您告诉我"),
    ],
)
def test_the_service_replies_in_the_chosen_language(message, profile_language, phrase):
    service = SafetyService(classifier=Classifier(), resources=SAFETY_RESOURCES_BY_REGION["default"])
    assessment = asyncio.run(
        service.assess(user_message=message, recent_history=[], profile_language=profile_language)
    )
    assert assessment.response_message.startswith(phrase)
