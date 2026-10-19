from backend.knowledge.models import (
    KnowledgeCitation,
    KnowledgeResourceInput,
    ResourceSectionInput,
    RetrievedKnowledgeChunk,
)
from backend.knowledge.policy import KnowledgeNeed, build_query_plan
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


def test_split_section_keeps_short_sections_single_chunk():
    chunks = split_section(
        heading="Regular sleep schedule",
        content="Try to go to bed and wake up at approximately the same time each day.",
    )
    assert len(chunks) == 1
    assert chunks[0].heading == "Regular sleep schedule"
    assert "same time each day" in chunks[0].content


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
