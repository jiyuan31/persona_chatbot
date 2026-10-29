"""How proposed memories are worded: short, about the user, readable on their own."""
import pytest

from backend.llm.provider import InvalidModelOutputError, _parse_structured
from backend.memory.models import (
    MemoryCandidate,
    MemoryExtractionResult,
    MemorySensitivity,
    MemoryType,
    readable_memory_value,
)
from backend.memory.policy import candidate_is_allowed, only_asks


def make_candidate(**overrides):
    values = {
        "memory_type": MemoryType.STABLE_PREFERENCE,
        "key": "hobby",
        "value": "Enjoys gardening",
        "confidence": 0.95,
        "sensitivity": MemorySensitivity.LOW,
        "explicitly_stated": True,
        "suitable_for_long_term_memory": True,
    }
    values.update(overrides)
    return MemoryCandidate(**values)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("The user is 72 years old", "Is 72 years old"),
        ("User enjoys gardening", "Enjoys gardening"),
        ("The user's favourite colour is blue", "Favourite colour is blue"),
        ("the user walks every morning", "Walks every morning"),
        ("Enjoys gardening", "Enjoys gardening"),
        ("Users group meets on Fridays", "Users group meets on Fridays"),
    ],
)
def test_a_leading_the_user_is_dropped(value, expected):
    assert readable_memory_value("hobby", value) == expected


def test_a_chinese_phrase_needs_no_label():
    assert readable_memory_value("morning_activity", "每天早上都去公园打太极拳") == "每天早上都去公园打太极拳"
    # A bare word still gets one.
    assert readable_memory_value("favourite_food", "饺子") == "Favourite food: 饺子"


@pytest.mark.parametrize(
    ("message", "asks"),
    [
        ("What foods should I eat more of to stay healthy at 70?", True),
        ("Is it ok to nap every afternoon at my age?", True),
        ("Give me some tips for staying organised", True),
        ("Hi! How much water should I drink each day?", True),
        ("Thanks. Any ideas for a rainy afternoon?", True),
        ("七十岁应该多吃什么？", True),
        ("这个运动适合老人吗", True),
        # Something told, even alongside a question.
        ("I'm 70, what should I eat to stay healthy?", False),
        ("Can you give me tips? I keep losing my keys.", False),
        ("I walk my dog every morning.", False),
        ("I'm 72, you know?", False),
        ("我七十岁了，应该吃什么？", False),
        ("我每天早上都去公园打太极拳。", False),
        # Nothing either way: leave it to the extractor (it finds nothing).
        ("Thank you!", False),
        ("", False),
    ],
)
def test_only_asks(message, asks):
    assert only_asks(message) is asks


@pytest.mark.parametrize(
    "text",
    [
        '{"candidates": []}\n```',  # a stray closing fence (seen from Gemma)
        '```json\n{"candidates": []}\n```',
        '```\n{"candidates": []}```',
    ],
)
def test_structured_output_in_a_code_fence_is_read(text):
    assert _parse_structured(text, MemoryExtractionResult).candidates == []


def test_other_invalid_output_is_still_an_error():
    with pytest.raises(InvalidModelOutputError):
        _parse_structured('{"candidates": [}', MemoryExtractionResult)


@pytest.mark.parametrize(
    ("value", "allowed"),
    [
        ("Has green tea and the newspaper after breakfast", True),
        (
            "Is interested in learning about daily habits for organization, such as using "
            "designated spots for items, to-do lists, and calendar reminders",
            False,
        ),
        ("Enjoys " + "very " * 14 + "long walks", False),  # 16 words
        ("每天早上都去公园打太极拳", True),
        ("每天早上都去公园打太极拳，然后和朋友一起喝茶聊天，下午在家里看书，晚上散步一小时", False),
    ],
)
def test_long_proposals_are_not_offered(value, allowed):
    assert candidate_is_allowed(make_candidate(value=value)) is allowed
