import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.knowledge.ingestion import ingest_resource
from backend.knowledge.models import (
    KnowledgeCitation,
    KnowledgeResourceInput,
    RetrievedKnowledgeChunk,
)
from backend.memory.models import MemoryExtractionResult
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


def _run_chat(monkeypatch, messages, respond_result=None):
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
        monkeypatch.setattr(main, "safety_service", None)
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
