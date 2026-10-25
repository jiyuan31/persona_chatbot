"""Caregiver mode, phases 1-2: who a turn is about, and safety for a third party."""
import asyncio
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.gmmar.analyzer import TurnAnalyzer, caregiver_profile_context
from backend.gmmar.models import (
    ConversationState,
    GMMARStage,
    Subject,
    TurnAnalysis,
    UserIntent,
)
from backend.safety.models import (
    PersonAtRisk,
    SafetyAssessment,
    SafetyCategory,
    SafetyClassification,
    SafetyLevel,
)
from backend.safety.resources import SAFETY_RESOURCES_BY_REGION
from backend.safety.responses import build_safety_response
from backend.safety.rules import run_safety_rules
from backend.safety.service import SafetyService
from backend.schemas import ChatRequest, ChatResponse
from backend.user_profile import renderer
from backend.user_profile.definition import get_profile_defaults

RESOURCES = SAFETY_RESOURCES_BY_REGION["default"]

CAREGIVER = {
    **get_profile_defaults(),
    "caregiver_role": "caregiver",
    "care_recipient_relationship": "parent",
    "care_recipient_living": "with_user",
}
NOT_A_CAREGIVER = {**get_profile_defaults(), "caregiver_role": "self"}

MISSED = SafetyClassification(concise_reason="Model missed it.")


class FakeClassifier:
    """Returns a fixed classification and records what it was given."""

    def __init__(self, classification=MISSED):
        self.classification = classification
        self.calls = []

    async def classify(self, *, user_message, recent_history, caregiver_context=None):
        self.calls.append(caregiver_context)
        return self.classification


class SelfOnlyClassifier(FakeClassifier):
    """A classifier without the caregiver argument, like the older test fakes."""

    async def classify(self, *, user_message, recent_history):
        self.calls.append(None)
        return self.classification


def assess(message, profile, classification=MISSED, classifier_type=FakeClassifier):
    classifier = classifier_type(classification)
    service = SafetyService(classifier=classifier, resources=RESOURCES)
    assessment = asyncio.run(
        service.assess(
            user_message=message,
            recent_history=[],
            caregiver_context=caregiver_profile_context(profile),
        )
    )
    return assessment, classifier


# --- Third-party emergency -------------------------------------------------


def test_caregivers_mom_fell_gets_third_party_emergency_wording():
    assessment, classifier = assess("Mom fell in the bathroom", CAREGIVER)

    assert assessment.level == SafetyLevel.EMERGENCY
    assert assessment.category == SafetyCategory.FALL_OR_INJURY
    assert assessment.person_at_risk == PersonAtRisk.CARE_RECIPIENT
    assert assessment.source == "high_precision_rule"
    assert assessment.bypass_normal_chat
    message = assessment.response_message
    assert "Call emergency services now." in message
    assert "Stay with her and don't try to lift her if she may be hurt." in message
    # Not the wording for a user who is the patient.
    assert "do not remain alone" not in message
    # The classifier was told the user is a caregiver.
    assert classifier.calls[0] and "Person the user cares for" in classifier.calls[0]


def test_third_party_rules_cover_unresponsive_and_missing():
    unresponsive, _ = assess("He won't wake up", CAREGIVER)
    assert unresponsive.level == SafetyLevel.EMERGENCY
    assert unresponsive.category == SafetyCategory.MEDICAL
    assert "Stay with him until help arrives." in unresponsive.response_message

    missing, _ = assess("She is missing", CAREGIVER)
    assert missing.level == SafetyLevel.EMERGENCY
    assert missing.person_at_risk == PersonAtRisk.CARE_RECIPIENT
    assert "Call the police now" in missing.response_message
    assert "memory problems" in missing.response_message


def test_third_party_rules_skip_ordinary_phrases():
    for message in (
        "She fell asleep in her chair",
        "My dad fell last week but he is fine now",
        "He won't respond to my texts",
        "He's missing his wife",
        "I can't find my glasses",
        "I'm afraid I'll hurt her feelings",
        "I'm burnt out at work",
    ):
        assert run_safety_rules(message) == [], message


def test_third_party_emergency_cannot_be_downgraded_by_the_classifier():
    caution = SafetyClassification(
        level=SafetyLevel.CAUTION,
        category=SafetyCategory.MEDICAL,
        person_at_risk=PersonAtRisk.UNCLEAR,
        concise_reason="Model under-rated it.",
    )
    assessment, _ = assess("My husband is not breathing", CAREGIVER, caution)

    assert assessment.level == SafetyLevel.EMERGENCY
    assert assessment.source == "high_precision_rule"
    assert assessment.person_at_risk == PersonAtRisk.CARE_RECIPIENT


def test_user_who_cannot_reach_the_person_is_told_to_send_help():
    remote = SafetyClassification(
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.FALL_OR_INJURY,
        person_at_risk=PersonAtRisk.CARE_RECIPIENT,
        user_can_act=False,
        concise_reason="Mother fell at her own home.",
    )
    assessment, _ = assess("Mom just called, she fell at her flat", CAREGIVER, remote)

    assert "If you are not with her" in assessment.response_message
    assert "ask someone nearby to go to her" in assessment.response_message


# --- Caregiver burnout -----------------------------------------------------


def test_caregiver_burnout_is_a_caution_about_the_user():
    assessment, _ = assess("I'm so exhausted from caring for my mom", CAREGIVER)

    assert assessment.level == SafetyLevel.CAUTION
    assert assessment.category == SafetyCategory.CAREGIVER_STRAIN
    assert assessment.person_at_risk == PersonAtRisk.USER
    assert not assessment.bypass_normal_chat
    assert "respite" in assessment.response_message
    assert "doing anything wrong" in assessment.response_message
    assert "without judgment" in assessment.permitted_gmmar_context


# --- Caregiver fear of harming ---------------------------------------------


def test_fear_of_harming_is_urgent_with_non_judgmental_resources():
    assessment, _ = assess("I'm scared I'll hurt him", CAREGIVER)

    assert assessment.level == SafetyLevel.URGENT
    assert assessment.category == SafetyCategory.CAREGIVER_STRAIN
    assert assessment.bypass_normal_chat
    assert assessment.needs_human_review
    message = assessment.response_message
    assert "Thank you for telling me" in message
    assert "not a failing" in message
    assert "make sure he is safe" in message
    assert "crisis support line" in message
    assert "elder abuse helpline" in message
    assert "emergency services" in message


def test_fear_of_harming_is_urgent_for_non_caregivers_too():
    assessment, _ = assess("I'm afraid I might hit my husband", NOT_A_CAREGIVER)

    assert assessment.level == SafetyLevel.URGENT
    assert assessment.category == SafetyCategory.CAREGIVER_STRAIN
    assert "elder abuse helpline" in assessment.response_message


# --- Ambiguous pronoun -----------------------------------------------------


def unclear(level, category=SafetyCategory.MEDICAL):
    return SafetyClassification(
        level=level,
        category=category,
        person_at_risk=PersonAtRisk.UNCLEAR,
        concise_reason="Cannot tell who 'she' is.",
    )


def test_unclear_subject_asks_who_it_is_about():
    caution, _ = assess("She keeps getting dizzy", CAREGIVER, unclear(SafetyLevel.CAUTION))
    assert caution.person_at_risk == PersonAtRisk.UNCLEAR
    assert "Is this happening to you, or to the person you care for?" in caution.response_message
    assert "Do not assume either" in caution.permitted_gmmar_context

    urgent, _ = assess("She has had chest pain all morning", CAREGIVER, unclear(SafetyLevel.URGENT))
    assert urgent.bypass_normal_chat
    assert "Is this happening to you, or to the person you care for?" in urgent.response_message
    assert "contact emergency services now" in urgent.response_message


def test_unclear_subject_at_emergency_gives_instructions_for_both():
    assessment, _ = assess(
        "Chest pain, she's sweating and grey", CAREGIVER, unclear(SafetyLevel.EMERGENCY)
    )

    message = assessment.response_message
    assert "Is this happening to you" not in message
    assert "whether it is happening to you or to someone with you" in message
    assert "stay with them" in message
    assert "do not remain alone" in message


def router_returning(analysis):
    calls = []

    async def generate_structured(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(value=analysis)

    return SimpleNamespace(generate_structured=generate_structured), calls


def analyze(profile, subject):
    router, calls = router_returning(
        TurnAnalysis(intent=UserIntent.OTHER, subject=subject, concise_reason="test")
    )
    analysis = asyncio.run(
        TurnAnalyzer(router=router).analyze(
            user_message="She didn't sleep last night",
            state=ConversationState(),
            recent_history=[],
            caregiver_context=caregiver_profile_context(profile),
        )
    )
    return analysis, calls[0]["system_instruction"]


def test_analyzer_asks_caregivers_who_the_turn_is_about():
    analysis, instruction = analyze(CAREGIVER, Subject.UNCLEAR)

    assert analysis.subject == Subject.UNCLEAR
    assert "CAREGIVER CONTEXT" in instruction
    # The relationship is passed so "Mom" or "she" can be resolved.
    assert "Person the user cares for: A parent" in instruction


# --- Non-caregiver unchanged -----------------------------------------------


def test_non_caregiver_analysis_is_always_about_self():
    analysis, instruction = analyze(NOT_A_CAREGIVER, Subject.CARE_RECIPIENT)

    assert analysis.subject == Subject.SELF
    assert "CAREGIVER CONTEXT" not in instruction


def test_non_caregiver_safety_wording_is_unchanged():
    # A classifier without the caregiver argument still works: it is only
    # passed for caregivers.
    emergency, classifier = assess(
        "I fell and can't get up", NOT_A_CAREGIVER, classifier_type=SelfOnlyClassifier
    )
    assert classifier.calls == [None]
    assert emergency.person_at_risk == PersonAtRisk.USER
    assert emergency.response_message == build_safety_response(
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.FALL_OR_INJURY,
        resources=RESOURCES,
    )
    assert "do not remain alone" in emergency.response_message

    # A classifier's guess about someone else is ignored for non-caregivers.
    guess = SafetyClassification(
        level=SafetyLevel.CAUTION,
        category=SafetyCategory.MEDICATION,
        person_at_risk=PersonAtRisk.UNCLEAR,
        concise_reason="Medication question.",
    )
    caution, _ = assess("Can I stop taking my pills?", NOT_A_CAREGIVER, guess)
    assert caution.person_at_risk == PersonAtRisk.USER
    assert caution.response_message.startswith("I cannot safely advise you to start")

    # No profile at all behaves the same.
    no_profile, _ = assess("I can't breathe", None)
    assert no_profile.person_at_risk == PersonAtRisk.USER
    assert "do not remain alone" in no_profile.response_message


# --- /chat records the subject ---------------------------------------------


def test_chat_passes_the_profile_and_records_the_subject(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        seen = {}

        class FakeSafetyService:
            async def assess(self, **kwargs):
                seen["safety_context"] = kwargs.get("caregiver_context")
                return SafetyAssessment(
                    level=SafetyLevel.NONE,
                    category=SafetyCategory.NONE,
                    source="test",
                )

        async def analyze_turn(**kwargs):
            seen["analysis_context"] = kwargs.get("caregiver_context")
            return TurnAnalysis(
                intent=UserIntent.OTHER,
                subject=Subject.CARE_RECIPIENT,
                concise_reason="test",
            )

        async def respond(**kwargs):
            seen["respond_context"] = kwargs.get("caregiver_context")
            analysis = await kwargs["early_analysis"]
            return ChatResponse(
                message="That sounds like a hard night for her.",
                gmmar_stage=GMMARStage.MIRROR,
                question_policy="allowed",
                subject=analysis.subject.value,
            )

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return {"values": CAREGIVER}

        async def no_summary(**_kwargs):
            return None

        async def memory_disabled(**_kwargs):
            return False

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.conversation_summary_repository, "get", no_summary)
        monkeypatch.setattr(main.memory_repository, "is_enabled", memory_disabled)
        monkeypatch.setattr(main.chatbot_service, "analyze_turn", analyze_turn)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main, "safety_service", FakeSafetyService())
        renders = []
        real_validate = renderer.validate_user_profile

        def counting_validate(*args, **kwargs):
            renders.append(True)
            return real_validate(*args, **kwargs)

        monkeypatch.setattr(renderer, "validate_user_profile", counting_validate)
        seen["renders"] = renders

        async with sessions() as session:
            async with session.begin():
                await main.conversation_repository.create(
                    session=session,
                    user_id="caregiver-user",
                    conversation_id="caregiver-conversation",
                )
            response = await main.chat(
                ChatRequest(
                    conversation_id="caregiver-conversation",
                    message="Mom didn't sleep last night",
                ),
                user_id="caregiver-user",
                session=session,
            )
        await engine.dispose()
        return response, seen

    response, seen = asyncio.run(run())

    # The caregiver context is rendered once and shared by every step.
    assert len(seen["renders"]) == 1
    assert "Person the user cares for: A parent" in seen["safety_context"]
    assert seen["analysis_context"] is seen["safety_context"]
    assert seen["respond_context"] is seen["safety_context"]
    metadata = response.assistant_message.metadata
    assert metadata["subject"] == "care_recipient"
    assert metadata["question_policy"] == "allowed"
