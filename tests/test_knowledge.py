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
