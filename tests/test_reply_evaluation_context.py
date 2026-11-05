"""What a reply records about how it was written (the model that answered,
the reply instructions' version, the user's reply settings), and how ratings
of it are broken down by those (backend/feedback)."""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.database.models import Conversation, Message
from backend.feedback.report import RatingRecord, summarize
from backend.feedback.repository import feedback_context
from backend.gmmar.generator import PROMPT_VERSION, ResponseGenerator
from backend.gmmar.models import ConversationState, GMMARStage, ResponseDraft
from backend.llm.models import RoutedResult
from backend.schemas import ChatRequest, ChatResponse
from backend.services.chatbot import reply_settings
from test_identity import CHAT, HISTORY, orchestrate
from test_repetition import EARLIER, _history, _respond


def _draft(model: str | None, **fields) -> ResponseDraft:
    draft = ResponseDraft(**fields)
    draft._answered_by = model
    return draft


# --- which model answered --------------------------------------------------------

def test_the_generator_records_the_model_that_answered():
    class Router:
        async def generate_structured(self, **_):
            return RoutedResult[ResponseDraft](
                value=ResponseDraft(main_response="Hello."), provider="gemini", model="gemini-fallback"
            )

    draft = asyncio.run(
        ResponseGenerator(router=Router()).generate(
            user_message="Hi",
            stage=GMMARStage.MIRROR,
            analysis=CHAT,
            state=ConversationState(),
            persona_instruction="",
            recent_history=[],
        )
    )
    assert draft.answered_by == "gemini-fallback"
    # Not part of what the model is asked to fill in.
    assert "answered_by" not in ResponseDraft.model_json_schema()["properties"]


def test_the_result_names_the_model_of_the_reply_that_was_kept():
    result, _ = orchestrate(_draft("model-a", main_response="That garden sounds lovely."), state=ConversationState(greeted=True))
    assert result.answered_by == "model-a"

    # A repeated first draft is replaced by its retry: the retry's model wrote it.
    fresh = "Looking after your mother on top of work is a lot to carry."
    result, _ = _respond([_draft("model-a", acknowledgment=EARLIER), _draft("model-b", acknowledgment=fresh)], _history(EARLIER))
    assert result.message == fresh
    assert result.answered_by == "model-b"

    # A retry that still repeats is dropped: the first draft's model stands.
    result, _ = _respond([_draft("model-a", acknowledgment=EARLIER), _draft("model-b", acknowledgment=EARLIER)], _history(EARLIER))
    assert result.answered_by == "model-a"


def test_the_fallback_reply_has_no_model():
    # A draft that was only a repeat introduction leaves nothing: the fixed fallback is used.
    result, _ = orchestrate(
        _draft("model-a", acknowledgment="I am Mei, an AI wellness assistant."),
        state=ConversationState(greeted=True),
        history=HISTORY,
    )
    assert result.message
    assert result.answered_by is None


# --- the user's settings and the prompt version ----------------------------------

def test_reply_settings_are_read_as_the_reply_reads_them():
    assert reply_settings({"response_length": "short", "ask_before_advice": False, "follow_up_frequency": "often"}) == {
        "response_length": "short",
        "ask_before_advice": False,
        "follow_up_frequency": "often",
    }
    # Unset or unknown values: what the reply actually used.
    assert reply_settings({"response_length": "huge"}) == {
        "response_length": "unknown",
        "ask_before_advice": True,
        "follow_up_frequency": "sometimes",
    }


def test_prompt_version_is_a_short_label_of_the_instructions():
    assert len(PROMPT_VERSION) == 8
    assert int(PROMPT_VERSION, 16) >= 0


# --- stored with the reply, never sent to the browser ------------------------------

def _chat(monkeypatch, response: ChatResponse):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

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

        async def respond(**_):
            return response.model_copy()

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main, "safety_service", None)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        async with sessions() as session:
            async with session.begin():
                await main.conversation_repository.create(session=session, user_id="user", conversation_id="c")
            sent = await main.chat(ChatRequest(conversation_id="c", message="My knee hurts today."), user_id="user", session=session)
        async with sessions() as session:
            reply = (
                await session.execute(select(Message).where(Message.role == "assistant"))
            ).scalars().one()
            conversation = await session.get(Conversation, "c")
        await engine.dispose()
        return sent, reply, conversation

    return asyncio.run(run())


SETTINGS = {"response_length": "short", "ask_before_advice": True, "follow_up_frequency": "sometimes"}


def test_a_written_reply_stores_its_model_prompt_version_and_settings(monkeypatch):
    sent, reply, conversation = _chat(
        monkeypatch, ChatResponse(message="That sounds sore.", answered_by="gemini-main", reply_settings=SETTINGS)
    )
    assert reply.message_metadata["answered_by"] == "gemini-main"
    assert reply.message_metadata["prompt_version"] == PROMPT_VERSION
    assert reply.message_metadata["reply_settings"] == SETTINGS
    # Kept on the server: not in what the browser gets.
    sent_json = sent.model_dump(mode="json")
    assert "answered_by" not in sent_json and "reply_settings" not in sent_json

    # A rating of it carries them, flattened.
    context = feedback_context(reply, conversation)
    assert context["answered_by"] == "gemini-main"
    assert context["prompt_version"] == PROMPT_VERSION
    assert {key: context[key] for key in SETTINGS} == SETTINGS
    assert "reply_settings" not in context


def test_a_reply_no_model_wrote_stores_none_of_it(monkeypatch):
    _, reply, conversation = _chat(monkeypatch, ChatResponse(message="The assistant is busy right now."))
    for key in ("answered_by", "prompt_version", "reply_settings"):
        assert key not in reply.message_metadata
    context = feedback_context(reply, conversation)
    assert "answered_by" not in context and "response_length" not in context


# --- the report ------------------------------------------------------------------

def test_the_report_breaks_ratings_down_by_model_prompt_and_settings():
    now = datetime.now(UTC)
    records = [
        RatingRecord(1, [], {"answered_by": "main", "prompt_version": "aaaa1111", "response_length": "short", "ask_before_advice": True, "follow_up_frequency": "often"}, None, now),
        RatingRecord(-1, ["too_long"], {"answered_by": "fallback", "prompt_version": "bbbb2222", "response_length": "detailed", "ask_before_advice": False, "follow_up_frequency": "sometimes"}, None, now),
        # Rated before these were recorded.
        RatingRecord(1, [], {"session_type": "talk"}, None, now),
    ]
    by = summarize(records)["by"]
    assert by["answered_by"]["fallback"]["helpful_rate"] == 0.0
    assert by["answered_by"]["main"]["helpful_rate"] == 1.0
    assert set(by["prompt_version"]) == {"aaaa1111", "bbbb2222", "unrecorded"}
    assert set(by["response_length"]) == {"short", "detailed", "unrecorded"}
    assert set(by["ask_before_advice"]) == {"true", "false", "unrecorded"}
    assert by["follow_up_frequency"]["unrecorded"]["rated"] == 1
