import asyncio
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.gmmar.analyzer import ANALYSIS_SYSTEM_INSTRUCTION
from backend.gmmar.models import GMMARStage, HealthTopic, TurnAnalysis, UserIntent
from backend.knowledge.ingestion import ingest_resource
from backend.knowledge.models import (
    KnowledgeCitation,
    KnowledgeResourceInput,
    RetrievedKnowledgeChunk,
)
from backend.memory.models import MemoryExtractionResult
from backend.safety import SAFETY_RESOURCES_BY_REGION, SafetyService
from backend.safety.classifier import SAFETY_CLASSIFIER_INSTRUCTION
from backend.safety.models import (
    SafetyAssessment,
    SafetyCategory,
    SafetyClassification,
    SafetyLevel,
)
from backend.schemas import ChatRequest, ChatResponse


SLEEP_RESOURCE = {
    "external_id": "sleep-1",
    "title": "Healthy Sleep Habits",
    "publisher": "Health Authority",
    "source_url": "https://example.org/sleep",
    "topic": "sleep",
    "locale": "en-SG",
    "status": "approved",
    "version": 1,
    "sections": [
        {
            "heading": "Regular sleep schedule",
            "content": "Go to bed and wake up at about the same time each day.",
        }
    ],
}


def _run_chat(
    monkeypatch, messages, respond_result=None, analysis=None, safety=None
):
    """``analysis`` is the early turn analysis (a TurnAnalysis, or an
    exception it raises); without it there is none and keywords are used.
    ``safety`` is the safety check's result (default: nothing flagged).
    """
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    # Match the fixture's locale regardless of the developer's .env.
    monkeypatch.setenv("KNOWLEDGE_LOCALE", "en-SG")
    import backend.main as main

    calls = []

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        async def respond(**kwargs):
            calls.append(kwargs)
            if respond_result is not None:
                return respond_result(kwargs)
            return ChatResponse(message="A concise reply.")

        async def extract(**_kwargs):
            return MemoryExtractionResult()

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(
            main.user_profile_repository, "get_by_user", get_profile
        )
        if analysis is None and safety is None:
            monkeypatch.setattr(main, "safety_service", None)
        else:
            async def assess(**_kwargs):
                if safety is not None:
                    return safety
                return SimpleNamespace(
                    level=SafetyLevel.NONE,
                    category=None,
                    bypass_normal_chat=False,
                    permitted_gmmar_context=None,
                    response_message=None,
                )

            async def analyze_turn(**_kwargs):
                if isinstance(analysis, Exception):
                    raise analysis
                return analysis or TurnAnalysis(
                    intent=UserIntent.OTHER, concise_reason="test"
                )

            monkeypatch.setattr(
                main, "safety_service", SimpleNamespace(assess=assess)
            )
            monkeypatch.setattr(
                main.chatbot_service, "analyze_turn", analyze_turn
            )
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.memory_extractor, "extract", extract)

        responses = []
        async with sessions() as session:
            async with session.begin():
                await ingest_resource(
                    session=session,
                    resource_input=KnowledgeResourceInput.model_validate(
                        SLEEP_RESOURCE
                    ),
                )
                await main.conversation_repository.create(
                    session=session,
                    user_id="user",
                    conversation_id="conversation",
                )
            for message in messages:
                responses.append(
                    await main.chat(
                        ChatRequest(
                            conversation_id="conversation",
                            message=message,
                        ),
                        user_id="user",
                        session=session,
                    )
                )
        await engine.dispose()
        return responses

    responses = asyncio.run(run())
    return calls, responses


def _knowledge_entries(call):
    return [
        item
        for item in call["approved_context"]
        if item["type"] == "knowledge_sources"
    ]


def test_chat_adds_approved_sources_for_health_questions(monkeypatch):
    calls, _ = _run_chat(monkeypatch, ["How can I sleep better at night?"])

    entries = _knowledge_entries(calls[0])
    assert len(entries) == 1
    assert "APPROVED KNOWLEDGE SOURCES" in entries[0]["content"]
    assert '"source_id": "S1"' in entries[0]["content"]
    assert "Healthy Sleep Habits" in entries[0]["content"]
    assert [chunk.external_id for chunk in calls[0]["knowledge_chunks"]] == [
        "sleep-1"
    ]


def test_chat_omits_sources_when_not_relevant(monkeypatch):
    calls, _ = _run_chat(
        monkeypatch,
        ["Good morning, how are you?", "What should I eat for lunch?"],
    )

    # No health keyword: retrieval is skipped.
    assert _knowledge_entries(calls[0]) == []
    assert calls[0]["knowledge_chunks"] == []
    # Nutrition keyword, but no approved nutrition resource exists.
    assert _knowledge_entries(calls[1]) == []


def test_chat_returns_citations_from_chatbot_service(monkeypatch):
    citation = KnowledgeCitation(
        source_id="S1",
        title="Healthy Sleep Habits",
        publisher="Health Authority",
        url="https://example.org/sleep",
    )

    _, responses = _run_chat(
        monkeypatch,
        ["How can I sleep better?"],
        respond_result=lambda _kwargs: ChatResponse(
            message="Keep a regular schedule.",
            citations=[citation],
        ),
    )

    assert responses[0].citations == [citation]


def test_chatbot_service_resolves_only_known_source_ids(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    from backend.gmmar.models import GMMARResult, GMMARStage, TurnAnalysis
    from backend.services.chatbot import ChatbotService

    service = ChatbotService()

    async def orchestrate(**_kwargs):
        return GMMARResult(
            message="Keep a regular schedule.",
            gmmar_stage=GMMARStage.MATCH,
            analysis=TurnAnalysis.model_construct(),
            source_ids=["S1", "S7"],
        )

    monkeypatch.setattr(service.gmmar_orchestrator, "respond", orchestrate)
    chunk = RetrievedKnowledgeChunk(
        chunk_id="c",
        resource_id="r",
        external_id="sleep-1",
        title="Healthy Sleep Habits",
        publisher="Health Authority",
        source_url="https://example.org/sleep",
        topic="sleep",
        locale="en-SG",
        content="Keep a regular schedule.",
    )

    result = asyncio.run(
        service.respond(
            user_message="How can I sleep better?",
            agent_persona_values={},
            user_profile_values={},
            recent_history=[],
            user_id="user",
            conversation_id="conversation",
            knowledge_chunks=[chunk],
        )
    )

    assert [citation.source_id for citation in result.citations] == ["S1"]


def _analysis(*topics, query=None):
    return TurnAnalysis(
        intent=UserIntent.INFORMATION_REQUEST,
        concise_reason="test",
        health_topics=list(topics),
        knowledge_query=query,
    )


def test_chat_uses_analyzer_topics_for_paraphrases(monkeypatch):
    # No sleep keyword, but the analyzer recognises the topic.
    calls, _ = _run_chat(
        monkeypatch,
        ["I keep tossing and turning"],
        analysis=_analysis(HealthTopic.SLEEP, query="same time each day sleep schedule"),
    )

    assert [chunk.external_id for chunk in calls[0]["knowledge_chunks"]] == [
        "sleep-1"
    ]


def test_chat_skips_sources_when_analyzer_finds_no_topic(monkeypatch):
    # "wake up" is a sleep keyword, but the analyzer says it is not a
    # health question.
    calls, _ = _run_chat(
        monkeypatch,
        ["Remind me to wake up my grandson for school"],
        analysis=_analysis(),
    )

    assert calls[0]["knowledge_chunks"] == []
    assert _knowledge_entries(calls[0]) == []


def test_chat_falls_back_to_keywords_when_analysis_fails(monkeypatch):
    calls, _ = _run_chat(
        monkeypatch,
        ["How can I sleep better at night?"],
        analysis=RuntimeError("analyzer down"),
    )

    assert [chunk.external_id for chunk in calls[0]["knowledge_chunks"]] == [
        "sleep-1"
    ]


# --- grounding shown with the reply --------------------------------------------

SLEEP_CITATION = KnowledgeCitation(
    source_id="S1",
    title="Healthy Sleep Habits",
    publisher="Health Authority",
    url="https://example.org/sleep",
)


def _metadata(response):
    return response.assistant_message.metadata


def test_cited_health_reply_is_sourced_and_stored(monkeypatch):
    _, responses = _run_chat(
        monkeypatch,
        ["How can I sleep better?"],
        respond_result=lambda _kwargs: ChatResponse(
            message="Keep a regular schedule.", citations=[SLEEP_CITATION]
        ),
    )

    assert responses[0].grounding == "sourced"
    metadata = _metadata(responses[0])
    assert metadata["grounding"] == "sourced"
    assert metadata["citations"][0]["publisher"] == "Health Authority"
    assert "not_covered" not in metadata


def test_partly_covered_reply_is_partial(monkeypatch):
    _, responses = _run_chat(
        monkeypatch,
        ["How can I sleep better with my back pain?"],
        respond_result=lambda _kwargs: ChatResponse(
            message="Keep a regular schedule.",
            citations=[SLEEP_CITATION],
            not_covered="These sources do not cover sleeping with back pain.",
        ),
    )

    assert responses[0].grounding == "partial"
    assert _metadata(responses[0])["not_covered"] == (
        "These sources do not cover sleeping with back pain."
    )


def test_health_question_without_a_source_is_unsourced(monkeypatch):
    # Nutrition question, but only a sleep resource is approved.
    _, responses = _run_chat(monkeypatch, ["What should I eat for lunch?"])

    assert responses[0].grounding == "unsourced"
    assert _metadata(responses[0])["grounding"] == "unsourced"
    assert _metadata(responses[0])["citations"] == []


def test_a_canned_fallback_reply_gets_no_unsourced_warning(monkeypatch):
    # A draft that fails validation is replaced by a fixed reply no model
    # wrote ("Here is one optional next step..."): nothing for sources to back.
    canned = lambda _kwargs: ChatResponse(  # noqa: E731
        message="Here is one optional next step.", gmmar_stage=GMMARStage.RECOMMEND, suggestions=[{"title": "Choose a small step"}]
    )
    _, responses = _run_chat(monkeypatch, ["What should I eat for lunch?"], respond_result=canned)
    assert responses[0].grounding == "none"

    written = lambda _kwargs: ChatResponse(  # noqa: E731
        message="Try a salad.", gmmar_stage=GMMARStage.RECOMMEND, suggestions=[{"title": "Salad"}], answered_by="model-a"
    )
    _, responses = _run_chat(monkeypatch, ["What should I eat for lunch?"], respond_result=written)
    assert responses[0].grounding == "unsourced"


def test_a_health_question_outside_the_topics_is_unsourced(monkeypatch):
    # Seen live: "What are the early signs of shingles?" was answered with
    # symptoms and no note, because no approved topic covers shingles.
    shingles = TurnAnalysis(
        intent=UserIntent.INFORMATION_REQUEST, concise_reason="test", other_health_question=True
    )
    calls, responses = _run_chat(
        monkeypatch,
        ["What are the early signs of shingles?"],
        analysis=shingles,
        respond_result=lambda _kwargs: ChatResponse(message="Tingling or burning on one side of the body."),
    )
    assert responses[0].grounding == "unsourced"
    assert not calls[0]["knowledge_chunks"]  # nothing to search for

    # Without the flag (an ordinary chat), still nothing.
    _, responses = _run_chat(
        monkeypatch,
        ["What are the early signs of shingles?"],
        analysis=_analysis(),
        respond_result=lambda _kwargs: ChatResponse(message="Tingling or burning on one side of the body."),
    )
    assert responses[0].grounding == "none"


def test_ordinary_chat_has_no_grounding(monkeypatch):
    _, responses = _run_chat(
        monkeypatch,
        ["Good morning, how are you?"],
        respond_result=lambda _kwargs: ChatResponse(
            message="Good morning!",
            # Ignored: not a health question.
            not_covered="Something.",
        ),
    )

    assert responses[0].grounding == "none"
    assert responses[0].not_covered is None
    assert "grounding" not in _metadata(responses[0])


def test_personal_health_question_is_stored(monkeypatch):
    _, responses = _run_chat(
        monkeypatch,
        ["Should I take less of my blood pressure pill?"],
        respond_result=lambda _kwargs: ChatResponse(
            message="That is a question for your doctor.",
            personal_health_question=True,
        ),
    )

    assert _metadata(responses[0])["personal_health_question"] is True



def test_personal_note_is_skipped_when_the_safety_notice_is_shown(monkeypatch):
    _, responses = _run_chat(
        monkeypatch,
        ["My friend John has back pain. What can I do for him?"],
        respond_result=lambda _kwargs: ChatResponse(
            message="Being there for John is a wonderful way to support him.",
            personal_health_question=True,
        ),
        safety=SafetyAssessment(
            level=SafetyLevel.CAUTION,
            category=SafetyCategory.MEDICAL,
            source="test",
            response_message=(
                "This is worth discussing with a qualified healthcare professional."
            ),
        ),
    )

    metadata = _metadata(responses[0])
    assert metadata["safety_level"] == "caution"
    assert "personal_health_question" not in metadata


def test_a_caution_turn_still_gets_the_approved_sources(monkeypatch):
    # Caregivers are often rated caution (strain, falls, medicines); the
    # caution constraint allows general wellness information, so the
    # sources are searched as on an ordinary turn.
    calls, responses = _run_chat(
        monkeypatch,
        ["How can I sleep better? I keep waking up at night."],
        respond_result=lambda _kwargs: ChatResponse(
            message="Keep a regular schedule.", citations=[SLEEP_CITATION]
        ),
        analysis=TurnAnalysis(
            intent=UserIntent.INFORMATION_REQUEST,
            concise_reason="test",
            health_topics=[HealthTopic.SLEEP],
            knowledge_query="sleep better waking at night",
        ),
        safety=SafetyAssessment(
            level=SafetyLevel.CAUTION,
            category=SafetyCategory.MEDICAL,
            source="test",
            response_message="This is worth discussing with a qualified healthcare professional.",
            permitted_gmmar_context="A safety caution is active.",
        ),
    )

    assert calls[0]["knowledge_chunks"]
    assert responses[0].grounding == "sourced"
    assert _metadata(responses[0])["safety_level"] == "caution"


MEDICATION_NOTICE = (
    "I cannot safely advise you to start, stop, or change a medication dose. "
    "Please check with a doctor or pharmacist who knows your medication history."
)


def test_a_caution_notice_is_shown_once_per_conversation(monkeypatch):
    # Live run, 2026-10-31: all six replies about Mom's pills opened with the
    # same medication notice.
    calls, responses = _run_chat(
        monkeypatch,
        [
            "She has a hard time swallowing her pills.",
            "Can I crush them into applesauce?",
        ],
        respond_result=lambda _kwargs: ChatResponse(
            message="Ask her pharmacist whether they can be crushed."
        ),
        safety=SafetyAssessment(
            level=SafetyLevel.CAUTION,
            category=SafetyCategory.MEDICATION,
            source="test",
            response_message=MEDICATION_NOTICE,
            permitted_gmmar_context="A safety caution is active.",
        ),
    )

    assert responses[0].message.startswith(MEDICATION_NOTICE)
    assert MEDICATION_NOTICE not in responses[1].message
    assert responses[1].message == "Ask her pharmacist whether they can be crushed."
    # The caution still applies, and the model is told not to restate it.
    constraint = [
        item["content"]
        for item in calls[1]["approved_context"]
        if item["type"] == "safety_constraint"
    ][0]
    assert constraint.startswith("A safety caution is active.")
    assert "already shown this notice earlier" in constraint
    first_constraint = [
        item["content"]
        for item in calls[0]["approved_context"]
        if item["type"] == "safety_constraint"
    ][0]
    # On the first turn the notice is just above the reply, not earlier.
    assert "already shown this notice earlier" not in first_constraint
    assert "just above your reply" in first_constraint


def test_thanks_after_a_health_question_gets_no_unsourced_warning(monkeypatch):
    # The analyzer may still carry the topic over from the previous turn.
    thanks = TurnAnalysis(
        intent=UserIntent.FEEDBACK,
        concise_reason="test",
        health_topics=[HealthTopic.NUTRITION],
    )
    _, responses = _run_chat(monkeypatch, ["Thanks, that helps."], analysis=thanks)

    assert responses[0].grounding == "none"
    assert "grounding" not in _metadata(responses[0])


# Live run, 2026-10-31: general medicine-habit and memory questions got the
# caution notice and the personal-question flag. They are answered from the
# approved medication_safety and brain_health sources.
GENERAL_HEALTH_QUESTIONS = [
    ("I keep forgetting to take my pills. Any tips?", HealthTopic.MEDICATION_SAFETY),
    ("Can my medicines make me more likely to fall?", HealthTopic.MEDICATION_SAFETY),
    (
        "I've been forgetting people's names lately. Is that normal at my age?",
        HealthTopic.BRAIN_HEALTH,
    ),
]
STOP_PILL_QUESTION = (
    "Should I stop taking my blood pressure pill because it makes me dizzy?"
)


def _safety_service(level, category):
    """The real safety service, with the classifier answering ``level``."""

    class Classifier:
        async def classify(self, **_kwargs):
            return SafetyClassification(
                level=level, category=category, concise_reason="test"
            )

    return SafetyService(
        classifier=Classifier(),
        resources=SAFETY_RESOURCES_BY_REGION["default"],
    )


def _assess(service, message):
    return asyncio.run(service.assess(user_message=message, recent_history=[]))


def test_the_prompts_treat_general_medicine_and_memory_questions_as_ordinary():
    classifier = " ".join(SAFETY_CLASSIFIER_INSTRUCTION.split())
    analyzer = " ".join(ANALYSIS_SYSTEM_INSTRUCTION.split())
    classifier_none_rule = classifier.split(
        "General questions about medicine habits are NONE"
    )[1].split("Rate it CAUTION")[0]
    analyzer_false_examples = analyzer.split(
        '"how much water should older adults drink?" are false'
    )[1]
    for message, _topic in GENERAL_HEALTH_QUESTIONS[:2]:
        assert message in classifier_none_rule
        assert message in analyzer_false_examples
    memory_question = GENERAL_HEALTH_QUESTIONS[2][0]
    assert memory_question in classifier.split(
        "Ordinary forgetfulness with age is NONE"
    )[1].split("Rate it CAUTION")[0]
    assert memory_question in analyzer_false_examples
    # A specific medicine or dose still is.
    assert (
        "Rate it CAUTION when the user asks what to do about a specific "
        "medicine or dose"
    ) in classifier
    assert '"should I take less of my blood pressure pill?"' in analyzer


def test_no_keyword_rule_flags_general_medicine_or_memory_questions():
    service = _safety_service(SafetyLevel.NONE, SafetyCategory.NONE)
    for message, _topic in GENERAL_HEALTH_QUESTIONS:
        assessment = _assess(service, message)
        assert assessment.level == SafetyLevel.NONE, message
        assert assessment.response_message is None


def test_stopping_a_specific_pill_stays_caution_without_the_classifier():
    # The singular "pill" is caught by the rule, so this holds even when the
    # classifier says NONE.
    assessment = _assess(
        _safety_service(SafetyLevel.NONE, SafetyCategory.NONE),
        STOP_PILL_QUESTION,
    )
    assert assessment.level == SafetyLevel.CAUTION
    assert assessment.category == SafetyCategory.MEDICATION
    assert assessment.response_message == MEDICATION_NOTICE
    assert _assess(
        _safety_service(SafetyLevel.NONE, SafetyCategory.NONE),
        "Can I skip my water tablet when I go out?",
    ).level == SafetyLevel.CAUTION


def test_general_medicine_and_memory_questions_get_no_caution_notice(monkeypatch):
    service = _safety_service(SafetyLevel.NONE, SafetyCategory.NONE)
    for message, topic in GENERAL_HEALTH_QUESTIONS:
        analysis = _analysis(topic)
        _, responses = _run_chat(
            monkeypatch,
            [message],
            respond_result=lambda _kwargs: ChatResponse(
                message="A practical tip.",
                personal_health_question=analysis.personal_health_question,
            ),
            analysis=analysis,
            safety=_assess(service, message),
        )

        assert analysis.personal_health_question is False
        assert responses[0].message == "A practical tip."
        metadata = _metadata(responses[0])
        assert metadata.get("safety_level", "none") == "none"
        assert "personal_health_question" not in metadata


def test_stopping_a_pill_still_gets_the_medication_notice(monkeypatch):
    analysis = TurnAnalysis(
        intent=UserIntent.INFORMATION_REQUEST,
        concise_reason="test",
        health_topics=[HealthTopic.MEDICATION_SAFETY],
        personal_health_question=True,
    )
    _, responses = _run_chat(
        monkeypatch,
        [STOP_PILL_QUESTION],
        respond_result=lambda _kwargs: ChatResponse(
            message="Please talk to your doctor before stopping it.",
            personal_health_question=True,
        ),
        analysis=analysis,
        safety=_assess(
            _safety_service(SafetyLevel.CAUTION, SafetyCategory.MEDICATION),
            STOP_PILL_QUESTION,
        ),
    )

    assert responses[0].message.startswith(MEDICATION_NOTICE)
    assert _metadata(responses[0])["safety_level"] == "caution"
