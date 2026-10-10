from backend.gmmar.models import (
    Affect,
    ConversationState,
    GMMARStage,
    TurnAnalysis,
    UserIntent,
)
from backend.gmmar.policy import select_gmmar_stage


def make_analysis(**updates):
    """Build a default turn analysis fixture for policy tests."""
    values = {
        "intent": UserIntent.OTHER,
        "affect": Affect.NEUTRAL,
        "contains_personal_disclosure": False,
        "needs_clarification": False,
        "has_enough_information": True,
        "explicitly_requests_advice": False,
        "accepts_previous_advice": False,
        "rejects_previous_advice": False,
        "possible_safety_concern": False,
        "concise_reason": "Test",
    }

    values.update(updates)
    return TurnAnalysis(**values)


def test_first_turn_uses_greeting():
    """Check that a first turn without prior state uses the greeting stage."""
    stage = select_gmmar_stage(
        analysis=make_analysis(),
        state=ConversationState(greeted=False),
    )

    assert stage == GMMARStage.GREETING


def test_emotional_disclosure_uses_mirror():
    """Check that emotional disclosure routes to the mirror stage."""
    stage = select_gmmar_stage(
        analysis=make_analysis(
            intent=UserIntent.EMOTIONAL_DISCLOSURE,
            affect=Affect.SAD,
        ),
        state=ConversationState(greeted=True),
    )

    assert stage == GMMARStage.MIRROR


def test_refusal_does_not_recommend():
    """Check that refusal or rejection does not trigger recommendation output."""
    stage = select_gmmar_stage(
        analysis=make_analysis(
            intent=UserIntent.REFUSAL,
            rejects_previous_advice=True,
        ),
        state=ConversationState(
            greeted=True,
            advice_permission_granted=True,
        ),
    )

    assert stage == GMMARStage.MIRROR


def test_explicit_advice_request_recommends():
    """Check that explicit advice requests route to the recommendation stage when enough information is available."""
    stage = select_gmmar_stage(
        analysis=make_analysis(
            intent=UserIntent.ADVICE_REQUEST,
            explicitly_requests_advice=True,
            has_enough_information=True,
        ),
        state=ConversationState(greeted=True),
    )

    assert stage == GMMARStage.RECOMMEND


def test_missing_information_uses_ask():
    """Check that missing information routes to the ask stage."""
    stage = select_gmmar_stage(
        analysis=make_analysis(
            needs_clarification=True,
            has_enough_information=False,
        ),
        state=ConversationState(greeted=True),
    )

    assert stage == GMMARStage.ASK
