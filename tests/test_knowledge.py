from datetime import UTC, datetime

from backend.knowledge.models import (
    KnowledgeCitation,
    KnowledgeResourceInput,
    ResourceSectionInput,
    RetrievedKnowledgeChunk,
)
from backend.gmmar.models import HealthTopic, ResponseDraft, TurnAnalysis, UserIntent
from backend.knowledge.grounding import Grounding, determine_grounding
from backend.knowledge.policy import (
    HEALTH_TOPIC_KEYWORDS,
    KnowledgeNeed,
    build_query_plan,
)
from backend.knowledge.text_processing import split_section
from backend.knowledge.validator import InvalidCitationError, validate_and_resolve_citations


def test_build_query_plan_requires_health_keywords():
    plan = build_query_plan(user_message="Good morning", locale="en-SG")
    assert plan.need == KnowledgeNeed.NONE

    sleep_plan = build_query_plan(user_message="How can I sleep better?", locale="en-SG")
    assert sleep_plan.need == KnowledgeNeed.WELLNESS_GUIDANCE
    assert sleep_plan.topics == ["sleep"]
    assert sleep_plan.locale == "en-SG"


def test_build_query_plan_matches_everyday_words_at_word_starts():
    def topics(message: str) -> list[str]:
        return build_query_plan(user_message=message, locale="en-US").topics

    assert topics("I keep waking up and napping in the afternoon") == ["sleep"]
    assert topics("What should I eat for breakfast?") == ["nutrition"]
    assert topics("How much salt is too much?") == ["nutrition"]
    assert topics("I never feel thirsty") == ["hydration"]
    assert topics("I'm on dialysis, should I drink more water?") == ["hydration"]
    # Keywords must start a word: no match inside other words.
    assert topics("That sounds great, thanks") == []
    assert topics("Can you pass me a napkin?") == []


def test_build_query_plan_new_topics_falls_connection_and_services():
    def topics(message: str) -> list[str]:
        return build_query_plan(user_message=message, locale="en-US").topics

    assert topics("I tripped on the rug and I'm scared of falling") == ["falls"]
    assert topics("I fell in the bathroom last month") == ["falls"]
    # The season is not a fall.
    assert topics("What should I do about the leaves this fall?") == []
    assert topics("I feel so lonely since my wife died") == ["social_connection"]
    assert topics("I need transportation to my doctor") == ["local_services"]
    assert "local_services" in topics("Is there anyone who can deliver meals to me?")
    assert topics("Who do I call about my Medicare plan?") == ["local_services"]


def test_build_query_plan_medicine_and_brain_health_topics():
    def topics(message: str) -> list[str]:
        return build_query_plan(user_message=message, locale="en-US").topics

    assert topics("How do I get rid of expired pills?") == ["medication_safety"]
    assert topics("I keep missing my medication doses") == ["medication_safety"]
    assert topics("I've become so forgetful lately, is that normal?") == ["brain_health"]
    assert topics("How can I keep my mind sharp?") == ["brain_health"]
    assert "brain_health" in topics("What are the signs of dementia?")
    # The app's own memory commands are not brain-health questions.
    assert topics("Please forget what I told you earlier") == []
    assert topics("Turn off memory") == []


def test_analyzer_topics_decide_when_available():
    # A paraphrase with no keyword: the analyzer's topic and query are used.
    plan = build_query_plan(
        user_message="I'm tossing and turning all night",
        locale="en-US",
        analysis_topics=["sleep"],
        analysis_query="trouble staying asleep at night",
    )
    assert plan.need == KnowledgeNeed.WELLNESS_GUIDANCE
    assert plan.topics == ["sleep"]
    assert plan.search_query == "trouble staying asleep at night"

    # Without a query, the message itself is searched.
    plan = build_query_plan(
        user_message="She barely eats anymore",
        locale="en-US",
        analysis_topics=["nutrition"],
    )
    assert plan.search_query == "She barely eats anymore"


def test_empty_analyzer_topics_override_keyword_false_hits():
    plan = build_query_plan(
        user_message="I spent the morning watering the plants",
        locale="en-US",
        analysis_topics=[],
    )
    assert plan.need == KnowledgeNeed.NONE
    # The keyword match alone would have searched hydration sources.
    assert build_query_plan(
        user_message="I spent the morning watering the plants", locale="en-US"
    ).topics == ["hydration"]


def test_unknown_analyzer_topics_are_ignored():
    plan = build_query_plan(
        user_message="Tell me about my knees",
        locale="en-US",
        analysis_topics=["joint_pain"],
    )
    assert plan.need == KnowledgeNeed.NONE


def test_health_topics_match_keyword_topics():
    assert {topic.value for topic in HealthTopic} == set(HEALTH_TOPIC_KEYWORDS)


def test_turn_analysis_trims_health_topics_and_query():
    analysis = TurnAnalysis(
        intent=UserIntent.INFORMATION_REQUEST,
        concise_reason="test",
        health_topics=["sleep", "sleep", "nutrition", "hydration", "physical_activity"],
        knowledge_query="  " + "x" * 400,
    )
    assert analysis.health_topics == [
        HealthTopic.SLEEP, HealthTopic.NUTRITION, HealthTopic.HYDRATION,
    ]
    assert analysis.knowledge_query == "x" * 300
    assert TurnAnalysis(
        intent=UserIntent.OTHER, concise_reason="test", knowledge_query="  "
    ).knowledge_query is None


def test_split_section_keeps_short_sections_single_chunk():
    chunks = split_section(
        heading="Regular sleep schedule",
        content="Try to go to bed and wake up at approximately the same time each day.",
    )
    assert len(chunks) == 1
    assert chunks[0].heading == "Regular sleep schedule"
    assert "same time each day" in chunks[0].content


def test_two_chunks_of_one_document_are_one_citation():
    def chunk(chunk_id, resource_id, title):
        return RetrievedKnowledgeChunk(
            chunk_id=chunk_id,
            resource_id=resource_id,
            external_id=title,
            title=title,
            publisher="CDC",
            source_url=f"https://example.org/{resource_id}",
            topic="physical_activity",
            locale="en-US",
            content="Aim for 150 minutes a week.",
            score=0.5,
        )

    chunks = [
        chunk("1", "guidelines", "Physical Activity Guidelines"),
        chunk("2", "guidelines", "Physical Activity Guidelines"),
        chunk("3", "basics", "Activity Basics"),
    ]
    citations = validate_and_resolve_citations(
        requested_source_ids=["S1", "S2", "S3", "S2"],
        chunks=chunks,
    )
    assert [(c.source_id, c.title) for c in citations] == [
        ("S1", "Physical Activity Guidelines"),
        ("S3", "Activity Basics"),
    ]


def test_validate_and_resolve_citations_rejects_unknown_sources():
    chunks = [
        RetrievedKnowledgeChunk(
            chunk_id="1",
            resource_id="1",
            external_id="sleep-1",
            title="Sleep Guidance",
            publisher="Health Authority",
            source_url="https://example.org",
            topic="sleep",
            locale="en-SG",
            content="Use a regular sleep schedule.",
            score=0.5,
        )
    ]

    citations = validate_and_resolve_citations(
        requested_source_ids=["S1"],
        chunks=chunks,
    )
    assert citations[0] == KnowledgeCitation(
        source_id="S1",
        title="Sleep Guidance",
        publisher="Health Authority",
        url="https://example.org",
    )

    try:
        validate_and_resolve_citations(
            requested_source_ids=["S99"],
            chunks=chunks,
        )
    except InvalidCitationError:
        return

    raise AssertionError("Expected InvalidCitationError for unknown source id")


def test_resource_input_schema_allows_reviewed_sections():
    raw = {
        "external_id": "sleep-1",
        "title": "Sleep Guidance",
        "publisher": "Health Authority",
        "source_url": "https://example.org/sleep",
        "topic": "sleep",
        "locale": "en-SG",
        "audience": "older_adults",
        "status": "approved",
        "version": 1,
        "sections": [
            {"heading": "Regular sleep schedule", "content": "Go to bed at a consistent time."}
        ],
    }

    resource = KnowledgeResourceInput.model_validate(raw)
    assert resource.sections[0].heading == "Regular sleep schedule"
    assert resource.sections[0].content.startswith("Go to bed")


def _resource(**overrides):
    raw = {
        "external_id": "sleep-1",
        "title": "Sleep Guidance",
        "publisher": "Health Authority",
        "source_url": "https://example.org/sleep",
        "topic": "sleep",
        "locale": "en-SG",
        "status": "approved",
        "version": 1,
        "sections": [
            {
                "heading": "Regular sleep schedule",
                "content": "Go to bed and wake up at a consistent time.",
            }
        ],
    }
    raw.update(overrides)
    return KnowledgeResourceInput.model_validate(raw)


async def _knowledge_sessions(resources):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from backend.database.base import Base
    from backend.knowledge.ingestion import ingest_resource

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as session:
        async with session.begin():
            for resource in resources:
                await ingest_resource(session=session, resource_input=resource)
    return engine, sessions


def test_extract_search_terms_drops_stopwords_and_stems():
    from backend.knowledge.repository import extract_search_terms

    assert extract_search_terms("How can I sleep better when walking?") == [
        "sleep",
        "better",
        "walk",
    ]


def test_sqlite_search_applies_approval_locale_and_review_filters():
    import asyncio
    from datetime import UTC, datetime, timedelta

    from backend.knowledge.repository import KnowledgeRepository

    async def run():
        now = datetime.now(UTC)
        engine, sessions = await _knowledge_sessions(
            [
                _resource(),
                _resource(external_id="draft", status="draft"),
                _resource(external_id="other-locale", locale="en-US"),
                _resource(
                    external_id="expired",
                    review_due_at=(now - timedelta(days=1)).isoformat(),
                ),
                _resource(
                    external_id="future-review",
                    review_due_at=(now + timedelta(days=30)).isoformat(),
                ),
                _resource(
                    external_id="meals",
                    topic="nutrition",
                    sections=[{"heading": "Meals", "content": "Eat vegetables."}],
                ),
            ]
        )
        repository = KnowledgeRepository()
        async with sessions() as session:
            topic_results = await repository.search_full_text(
                session=session,
                query="How can I sleep better?",
                locale="en-SG",
                topics=["sleep"],
            )
            term_results = await repository.search_full_text(
                session=session,
                query="vegetables",
                locale="en-SG",
            )
            no_match = await repository.search_full_text(
                session=session,
                query="astronomy",
                locale="en-SG",
            )
        await engine.dispose()

        assert sorted(chunk.external_id for chunk in topic_results) == [
            "future-review",
            "sleep-1",
        ]
        assert all(chunk.score > 0.01 for chunk in topic_results)
        assert [chunk.external_id for chunk in term_results] == ["meals"]
        assert no_match == []

    asyncio.run(run())


def test_sqlite_search_ranks_by_term_hits_within_topic():
    import asyncio

    from backend.knowledge.repository import KnowledgeRepository

    async def run():
        engine, sessions = await _knowledge_sessions(
            [
                _resource(
                    external_id="walk",
                    topic="physical_activity",
                    sections=[
                        {"heading": "Walking", "content": "A short daily walk helps."}
                    ],
                ),
                _resource(
                    external_id="strength",
                    topic="physical_activity",
                    sections=[{"heading": "Strength", "content": "Lift light weights."}],
                ),
            ]
        )
        async with sessions() as session:
            results = await KnowledgeRepository().search_full_text(
                session=session,
                query="Is walking good for me?",
                locale="en-SG",
                topics=["physical_activity"],
            )
        await engine.dispose()

        assert [chunk.external_id for chunk in results] == ["walk", "strength"]
        assert results[0].score > results[1].score

    asyncio.run(run())


def test_resolve_known_citations_drops_unknown_ids():
    from backend.knowledge.validator import resolve_known_citations

    chunk = RetrievedKnowledgeChunk(
        chunk_id="1",
        resource_id="1",
        external_id="sleep-1",
        title="Sleep Guidance",
        publisher="Health Authority",
        source_url="https://example.org",
        topic="sleep",
        locale="en-SG",
        content="Use a regular sleep schedule.",
    )
    citations = resolve_known_citations(
        requested_source_ids=["S9", "S1", "S1"],
        chunks=[chunk],
    )
    assert [citation.source_id for citation in citations] == ["S1"]


def test_grounding_is_decided_from_question_citations_and_gaps():
    citation = KnowledgeCitation(
        source_id="S1", title="T", publisher="P", url="https://example.org"
    )

    def grounding(**kwargs):
        return determine_grounding(
            **{"health_question": True, "citations": [], "not_covered": None, **kwargs}
        )

    assert grounding(health_question=False, citations=[citation]) == Grounding.NONE
    assert grounding() == Grounding.UNSOURCED
    # A gap note without a citation is still unsourced.
    assert grounding(not_covered="Gap.") == Grounding.UNSOURCED
    assert grounding(citations=[citation]) == Grounding.SOURCED
    assert grounding(citations=[citation], not_covered="Gap.") == Grounding.PARTIAL


def test_response_draft_trims_not_covered():
    assert ResponseDraft(not_covered="   ").not_covered is None
    assert ResponseDraft(not_covered="x" * 400).not_covered == "x" * 300


def test_citations_carry_the_review_date():
    reviewed = datetime(2026, 10, 19, tzinfo=UTC)
    chunk = RetrievedKnowledgeChunk(
        chunk_id="1", resource_id="1", external_id="sleep-1",
        title="Sleep Guidance", publisher="Health Authority",
        source_url="https://example.org", topic="sleep", locale="en-SG",
        content="Use a regular sleep schedule.", reviewed_at=reviewed,
    )

    citations = validate_and_resolve_citations(
        requested_source_ids=["S1"], chunks=[chunk]
    )
    assert citations[0].reviewed_at == reviewed


def test_unsourced_is_only_shown_when_the_user_asked_something():
    citation = KnowledgeCitation(
        source_id="S1", title="T", publisher="P", url="https://example.org"
    )
    # "Thanks, that helps" after a sleep question: no warning.
    assert determine_grounding(
        health_question=True, citations=[], not_covered=None, asked=False
    ) == Grounding.NONE
    # Sources a reply did use are still shown.
    assert determine_grounding(
        health_question=True, citations=[citation], not_covered=None, asked=False
    ) == Grounding.SOURCED


def test_unsourced_is_not_shown_on_a_reply_that_only_asks():
    # Seen live: "I'd like to go out." got "Would you like some gentle ideas
    # for going out?" with "Not from approved sources" under it.
    assert determine_grounding(
        health_question=True, citations=[], not_covered=None, asked=True, answered=False
    ) == Grounding.NONE
    assert determine_grounding(
        health_question=True, citations=[], not_covered=None, asked=True, answered=True
    ) == Grounding.UNSOURCED


def test_asks_for_information_uses_the_analysis_or_the_wording():
    from backend.knowledge.grounding import asks_for_information

    assert asks_for_information(message="Thanks, that helps.", intent="feedback") is False
    assert asks_for_information(message="How much water?", intent="information_request")
    assert asks_for_information(message="I can't sleep", intent="emotional_disclosure", requests_advice=True)
    # Without an analysis: question marks and question openings.
    assert asks_for_information(message="Thanks, that helps.", intent=None) is False
    assert asks_for_information(message="Is it ok to nap", intent=None)
    assert asks_for_information(message="Island trip was fun", intent=None) is False
