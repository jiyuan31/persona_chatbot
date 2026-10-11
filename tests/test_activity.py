import pytest
from pydantic import ValidationError

from backend.activity.models import (
    ActivityCatalogInput,
    ActivityReadiness,
    ReadinessStatus,
)
from backend.activity.policy import (
    activity_request_cancelled,
    activity_request_detected,
    evaluate_activity_readiness,
    parse_readiness_answer,
    requested_activity_categories,
)


def test_walking_requires_explicit_readiness():
    decision = evaluate_activity_readiness(
        activity={
            "eligibility_rules": {
                "requires_independent_walking": True,
            }
        },
        readiness=ActivityReadiness(),
    )

    assert decision.status == ReadinessStatus.NEEDS_INFORMATION
    assert decision.missing_field == "can_walk_independently"
    assert decision.message


def test_current_dizziness_blocks_eligible_activity():
    decision = evaluate_activity_readiness(
        activity={
            "eligibility_rules": {
                "exclude_if_current_dizziness": True,
            }
        },
        readiness=ActivityReadiness(current_dizziness=True),
    )

    assert decision.status == ReadinessStatus.PROFESSIONAL_REVIEW


def test_activity_without_required_readiness_is_eligible():
    decision = evaluate_activity_readiness(
        activity={"eligibility_rules": {}},
        readiness=ActivityReadiness(),
    )

    assert decision.status == ReadinessStatus.ELIGIBLE


def test_activity_request_requires_topic_and_request_language():
    assert activity_request_detected("Can you suggest an easy walk?")
    assert not activity_request_detected("I went for a walk yesterday.")
    assert requested_activity_categories("Can you suggest a walk?") == [
        "walking"
    ]
    assert requested_activity_categories("Suggest any activity") is None
    assert activity_request_detected("Can you suggest a breathing exercise?")
    assert requested_activity_categories("Suggest relaxed breathing") == [
        "breathing"
    ]
    assert activity_request_cancelled("Not today, please")


def test_readiness_parser_uses_the_question_context():
    assert parse_readiness_answer(
        "can_walk_independently",
        "Yes, I walk with my cane.",
    ) is True
    assert parse_readiness_answer(
        "can_walk_independently",
        "I had surgery recently.",
    ) is None
    assert parse_readiness_answer("recent_surgery", "I had surgery recently.") is True
    assert parse_readiness_answer("recent_surgery", "Maybe, it depends") is None


def test_unknown_declared_exclusion_requires_a_question():
    decision = evaluate_activity_readiness(
        activity={
            "eligibility_rules": {
                "exclude_if_recent_surgery": True,
            }
        },
        readiness=ActivityReadiness(),
    )

    assert decision.status == ReadinessStatus.NEEDS_INFORMATION
    assert decision.missing_field == "recent_surgery"


def test_current_symptom_blocks_activity_even_if_not_declared():
    decision = evaluate_activity_readiness(
        activity={"eligibility_rules": {}},
        readiness=ActivityReadiness(current_chest_discomfort=True),
    )

    assert decision.status == ReadinessStatus.PROFESSIONAL_REVIEW


def test_approved_catalog_requires_review_and_media():
    with pytest.raises(ValidationError):
        ActivityCatalogInput.model_validate(
            {
                "id": "gentle_walk",
                "title": "Gentle walk",
                "category": "walking",
                "status": "approved",
                "summary": "A short walk.",
                "instructions": ["Use reviewed instructions."],
                "stop_conditions": ["Use reviewed stop conditions."],
                "reviewer": "Reviewer",
                "reviewed_at": "2026-10-01T00:00:00Z",
                "media": [],
            }
        )


def test_activity_media_rejects_external_urls():
    with pytest.raises(ValidationError):
        ActivityCatalogInput.model_validate(
            {
                "id": "draft_walk",
                "title": "Draft walk",
                "category": "walking",
                "summary": "Draft record, not for recommendation.",
                "media": [
                    {
                        "media_type": "image",
                        "media_url": "https://example.org/demo.png",
                        "alt_text": "Draft image",
                    }
                ],
            }
        )
