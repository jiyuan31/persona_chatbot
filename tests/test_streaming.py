import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.gmmar.models import GMMARStage, ResponseDraft, TurnAnalysis, UserIntent
from backend.gmmar.identity import strip_ai_self_references
from backend.gmmar.orchestrator import GMMAROrchestrator
from backend.gmmar.session_modes import SessionType
from backend.gmmar.state_repository import ConversationStateRepository
from backend.gmmar.streaming import SentenceStream, partial_fields
from backend.llm.provider import GeminiProvider, InvalidModelOutputError
from backend.memory.models import MemoryExtractionResult
from backend.safety.models import SafetyAssessment, SafetyCategory, SafetyLevel
from backend.schemas import ChatRequest, ChatResponse


def _prefixes(text: str, step: int = 1) -> list[str]:
    return [text[:end] for end in range(step, len(text) + 1, step)] + [text]


def _stream(**options) -> tuple[SentenceStream, list[str]]:
    sent: list[str] = []

    async def emit(delta: str) -> None:
        sent.append(delta)

    defaults = {"strip_identity": True, "questions_allowed": True}
    return SentenceStream(emit=emit, **(defaults | options)), sent


def _feed_all(stream: SentenceStream, draft: dict) -> None:
    async def run():
        for prefix in _prefixes(json.dumps(draft, ensure_ascii=False)):
            await stream.feed(prefix)

    asyncio.run(run())


# --- Reading JSON that is cut off ------------------------------------------


def test_partial_fields_reads_a_string_that_is_still_open():
    assert partial_fields('{"acknowledgment": "Thank you for') == {
        "acknowledgment": ("Thank you for", False)
    }


def test_partial_fields_reads_complete_and_non_string_values():
    fields = partial_fields(
        '{"acknowledgment": null, "suggestions": [{"title": "a, b}"}], "main_response": "Hi'
    )
    assert fields["acknowledgment"] == (None, True)
    assert fields["suggestions"] == (None, True)
    assert fields["main_response"] == ("Hi", False)


def test_partial_fields_waits_for_a_cut_off_escape():
    assert partial_fields('{"main_response": "Line one\\') == {
        "main_response": ("Line one", False)
    }
    assert partial_fields('{"main_response": "Line one\\nTwo \\"x\\"') == {
        "main_response": ('Line one\nTwo "x"', False)
    }


def test_partial_fields_joins_a_surrogate_pair_across_chunks():
    assert partial_fields('{"main_response": "Hi \\ud83d') == {
        "main_response": ("Hi ", False)
    }
    assert partial_fields('{"main_response": "Hi \\ud83d\\ude0a"}') == {
        "main_response": ("Hi \U0001F60A", True)
    }


def test_partial_fields_ignores_text_that_is_not_an_object():
    assert partial_fields("") == {}
    assert partial_fields("```json") == {}


# --- What is released ------------------------------------------------------


def test_only_complete_sentences_are_released():
    stream, sent = _stream()

    async def run():
        await stream.feed('{"acknowledgment": "That sounds tiring. I hear')
        assert "".join(sent) == "That sounds tiring."
        await stream.feed('{"acknowledgment": "That sounds tiring. I hear you."')
        assert "".join(sent) == "That sounds tiring. I hear you."

    asyncio.run(run())


def test_main_response_follows_the_acknowledgment():
    stream, sent = _stream()
    _feed_all(
        stream,
        {
            "acknowledgment": "That sounds tiring.",
            "main_response": "A short walk can help.\nRest matters too.",
            "question": "Would you like more ideas?",
        },
    )
    assert "".join(sent) == "That sounds tiring.\n\nA short walk can help.\nRest matters too."
    assert stream.sent == "".join(sent)


def test_main_response_waits_until_the_acknowledgment_is_known():
    stream, sent = _stream()

    async def run():
        await stream.feed('{"main_response": "A short walk can help. More')

    asyncio.run(run())
    assert sent == []


def test_ai_caveats_and_introductions_are_never_released():
    acknowledgment = "I'm Mei, your AI companion. Gardening sounds lovely."
    main_response = "As an AI, I don't garden, but I enjoy hearing about it. Tomatoes like sun."
    stream, sent = _stream()
    _feed_all(stream, {"acknowledgment": acknowledgment, "main_response": main_response})

    text = "".join(sent)
    assert "AI" not in text
    # The same text the final identity check keeps.
    assert text == "\n\n".join(
        [strip_ai_self_references(acknowledgment), strip_ai_self_references(main_response)]
    )


def test_caveats_are_kept_when_the_turn_may_mention_them():
    stream, sent = _stream(strip_identity=False)
    _feed_all(stream, {"acknowledgment": "I am an AI assistant. Nice to meet you."})
    assert "".join(sent) == "I am an AI assistant. Nice to meet you."


def test_a_lone_greeting_is_held_until_something_follows():
    stream, sent = _stream()

    async def run():
        await stream.feed('{"acknowledgment": "Hello! It')
        assert sent == []
        await stream.feed('{"acknowledgment": "Hello! It is good to hear from you."')
        assert "".join(sent) == "Hello! It is good to hear from you."

    asyncio.run(run())


def test_a_greeting_that_stays_alone_is_never_released():
    stream, sent = _stream()
    _feed_all(stream, {"acknowledgment": "Hello!", "main_response": None})
    assert sent == []


def test_questions_in_the_acknowledgment_are_dropped():
    stream, sent = _stream()
    _feed_all(
        stream,
        {"acknowledgment": "How are you? I am glad you wrote.", "main_response": "Rest is good."},
    )
    assert "".join(sent) == "I am glad you wrote.\n\nRest is good."


def test_release_stops_at_a_question_when_one_is_allowed():
    stream, sent = _stream(questions_allowed=True)
    _feed_all(
        stream,
        {
            "acknowledgment": "Thanks.",
            "main_response": "Walking helps. Do you like walking? Swimming is gentle too.",
        },
    )
    assert "".join(sent) == "Thanks.\n\nWalking helps."


def test_questions_are_dropped_when_none_are_allowed():
    stream, sent = _stream(questions_allowed=False)
    _feed_all(
        stream,
        {
            "acknowledgment": "Thanks.",
            "main_response": "Walking helps. Do you like walking? Swimming is gentle too.",
        },
    )
    assert "".join(sent) == "Thanks.\n\nWalking helps. Swimming is gentle too."


def test_a_restart_from_another_model_stops_release():
    stream, sent = _stream()

    async def run():
        await stream.feed('{"acknowledgment": "First model wrote this. And')
        await stream.feed('{"acknowledgment": "Second')
        await stream.feed('{"acknowledgment": "Second model. Different."}')

    asyncio.run(run())
    assert sent == ["First model wrote this."]


# --- Orchestrator ----------------------------------------------------------


class StreamingGenerator:
    def __init__(self, drafts):
        self.drafts = list(drafts)
        self.calls = []

    async def generate(self, **kwargs):
        self.calls.append(kwargs)
        draft = self.drafts.pop(0)
        on_text = kwargs.get("on_text")
        if on_text is not None:
            for prefix in _prefixes(draft.model_dump_json(), step=7):
                await on_text(prefix)
        return draft


class FixedAnalyzer:
    async def analyze(self, **_kwargs):
        return TurnAnalysis(intent=UserIntent.INFORMATION_REQUEST, concise_reason="test")


def _orchestrate(generator, session_type=SessionType.TALK, stream=True, **options):
    sent: list[str] = []

    async def on_text(delta):
        sent.append(delta)

    orchestrator = GMMAROrchestrator(
        analyzer=FixedAnalyzer(),
        generator=generator,
        state_repository=ConversationStateRepository(),
    )
    result = asyncio.run(
        orchestrator.respond(
            user_id="user",
            conversation_id="conversation",
            user_message="What helps with sleep?",
            persona_instruction="",
            recent_history=[{"role": "model", "text": "Hello."}],
            session_type=session_type,
            on_text=on_text if stream else None,
            **options,
        )
    )
    return result, sent


def test_orchestrator_streams_the_first_draft():
    generator = StreamingGenerator(
        [
            ResponseDraft(
                acknowledgment="Good question.",
                main_response="A regular bedtime helps. Light evening meals help too.",
            )
        ]
    )
    result, sent = _orchestrate(generator)

    assert "".join(sent) == "Good question.\n\nA regular bedtime helps. Light evening meals help too."
    assert result.message.startswith("".join(sent))
    assert result.gmmar_stage == GMMARStage.MATCH


def _long_draft():
    return ResponseDraft(
        acknowledgment="That is a very common thing to wonder about.",
        main_response=" ".join(["Sleep"] * 40) + ".",
        question="Would you like a few gentle ideas for deeper rest?",
    )


def test_a_streamed_acknowledgment_is_not_removed_to_fit_the_length():
    result, sent = _orchestrate(StreamingGenerator([_long_draft()]), max_words=45)

    shown = "".join(sent)
    assert shown.startswith("That is a very common thing to wonder about.")
    # Nothing already on screen vanishes: the final reply still starts with it.
    assert result.message.startswith(shown)
    assert "Would you like" not in result.message  # the unstreamed question went


def test_without_streaming_the_acknowledgment_is_trimmed_too():
    result, _ = _orchestrate(StreamingGenerator([_long_draft()]), stream=False, max_words=45)

    assert not result.message.startswith("That is")
    assert "Would you like" not in result.message


def test_journaling_replies_are_not_streamed():
    generator = StreamingGenerator(
        [ResponseDraft(acknowledgment="That was a full day.", main_response="It sounds like a lot.")]
    )
    _, sent = _orchestrate(generator, session_type=SessionType.JOURNAL)

    assert sent == []
    assert "on_text" not in generator.calls[0]


# --- Provider --------------------------------------------------------------


def _fake_client(chunks):
    async def stream():
        for chunk in chunks:
            if isinstance(chunk, Exception):
                raise chunk
            yield SimpleNamespace(text=chunk)

    async def generate_content_stream(**_kwargs):
        return stream()

    return SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(generate_content_stream=generate_content_stream))
    )


def test_provider_passes_the_text_so_far_and_parses_the_result():
    provider = GeminiProvider(client=_fake_client(['{"acknowledgment": "Hi', ' there."}']))
    seen = []

    async def on_text(text):
        seen.append(text)

    draft = asyncio.run(
        provider.generate_structured(
            model="m",
            contents="x",
            system_instruction="",
            response_schema=ResponseDraft,
            temperature=0.0,
            on_text=on_text,
        )
    )
    assert seen == ['{"acknowledgment": "Hi', '{"acknowledgment": "Hi there."}']
    assert draft.acknowledgment == "Hi there."


def test_provider_rejects_an_unfinished_stream():
    provider = GeminiProvider(client=_fake_client(['{"acknowledgment": "Hi']))

    async def on_text(_text):
        pass

    with pytest.raises(InvalidModelOutputError):
        asyncio.run(
            provider.generate_structured(
                model="m",
                contents="x",
                system_instruction="",
                response_schema=ResponseDraft,
                temperature=0.0,
                on_text=on_text,
            )
        )


# --- /chat/stream ----------------------------------------------------------


def _parse_events(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def _run_stream(monkeypatch, respond, *, conversation_id="conversation", safety_level=None):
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

        async def extract(**_kwargs):
            return MemoryExtractionResult()

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.memory_extractor, "extract", extract)
        if safety_level is None:
            monkeypatch.setattr(main, "safety_service", None)
        else:
            async def assess(**_kwargs):
                return SafetyAssessment(
                    level=safety_level,
                    category=SafetyCategory.MEDICAL,
                    source="test",
                    response_message="Please take care.",
                )

            async def analyze_turn(**_kwargs):
                return TurnAnalysis(intent=UserIntent.OTHER, concise_reason="test")

            monkeypatch.setattr(main, "safety_service", SimpleNamespace(assess=assess))
            monkeypatch.setattr(main.chatbot_service, "analyze_turn", analyze_turn)

        async with sessions() as session:
            async with session.begin():
                await main.conversation_repository.create(
                    session=session,
                    user_id="user",
                    conversation_id="conversation",
                )
            response = await main.chat_stream(
                ChatRequest(conversation_id=conversation_id, message="How do I sleep better?"),
                user_id="user",
                session=session,
            )
            body = "".join([chunk async for chunk in response.body_iterator])
            async with session.begin():
                saved = await main.conversation_repository.get_recent(
                    session=session,
                    user_id="user",
                    conversation_id="conversation",
                    limit=5,
                )
        await engine.dispose()
        return response, _parse_events(body), saved

    return asyncio.run(run())


def test_stream_sends_deltas_then_the_saved_reply(monkeypatch):
    async def respond(**kwargs):
        await kwargs["on_text"]("Keep a regular bedtime.")
        await kwargs["on_text"](" Dim the lights.")
        return ChatResponse(message="Keep a regular bedtime. Dim the lights. What time do you sleep?")

    response, events, saved = _run_stream(monkeypatch, respond)

    assert response.media_type == "text/event-stream"
    assert [name for name, _ in events] == ["delta", "delta", "done"]
    assert events[0][1] == {"text": "Keep a regular bedtime."}
    done = events[-1][1]
    assert done["message"].endswith("What time do you sleep?")
    assert done["assistant_message"]["content"] == done["message"]
    assert saved[-1]["content"] == done["message"]
    assert "stream_replaced" not in saved[-1]["metadata"]


def test_stream_records_when_the_checked_reply_replaced_the_text(monkeypatch):
    async def respond(**kwargs):
        await kwargs["on_text"]("Something else entirely.")
        return ChatResponse(message="Keep a regular bedtime.")

    _, events, saved = _run_stream(monkeypatch, respond)

    assert events[-1][1]["message"] == "Keep a regular bedtime."
    assert saved[-1]["metadata"]["stream_replaced"] is True


def test_a_caution_turn_streams_its_notice_first_then_the_reply(monkeypatch):
    sent_before_reply = []

    async def respond(**kwargs):
        # The notice is on its way before the reply model is even asked.
        sent_before_reply.append(True)
        await kwargs["on_text"]("Rest well.")
        return ChatResponse(message="Rest well.")

    _, events, saved = _run_stream(monkeypatch, respond, safety_level=SafetyLevel.CAUTION)

    assert sent_before_reply == [True]
    assert events[0] == ("delta", {"text": "Please take care.\n\n"})
    assert events[1] == ("delta", {"text": "Rest well."})
    assert events[-1][0] == "done"
    assert events[-1][1]["message"] == "Please take care.\n\nRest well."
    # The streamed text was exactly what was saved.
    assert "stream_replaced" not in saved[-1]["metadata"]


def test_a_caution_turn_shows_its_notice_even_when_the_reply_is_not_streamed(monkeypatch):
    # A journaling reply, for one, is not streamed (see the orchestrator).
    async def respond(**_kwargs):
        return ChatResponse(message="Rest well.")

    _, events, _ = _run_stream(monkeypatch, respond, safety_level=SafetyLevel.CAUTION)

    assert [name for name, _ in events] == ["delta", "done"]
    assert events[0][1] == {"text": "Please take care.\n\n"}
    assert events[-1][1]["message"].startswith("Please take care.")


def test_stream_is_not_offered_for_an_urgent_turn(monkeypatch):
    calls = []

    async def respond(**kwargs):
        calls.append(kwargs)
        return ChatResponse(message="Please get help now.")

    _, events, _ = _run_stream(monkeypatch, respond, safety_level=SafetyLevel.URGENT)

    assert all("on_text" not in call for call in calls)
    assert [name for name, _ in events] == ["done"]


def test_the_saved_reply_records_how_long_each_step_took(monkeypatch):
    async def respond(**kwargs):
        await kwargs["on_text"]("Rest well.")
        return ChatResponse(message="Rest well.")

    _, _, saved = _run_stream(monkeypatch, respond, safety_level=SafetyLevel.NONE)

    timings = saved[-1]["metadata"]["timings_ms"]
    assert {"setup", "safety", "analysis", "first_text", "reply"} <= set(timings)
    assert timings["setup"] <= timings["safety"] <= timings["reply"]
    assert timings["first_text"] <= timings["reply"]


def test_stream_errors_before_any_text_are_http_errors(monkeypatch):
    async def respond(**_kwargs):
        raise AssertionError("not reached")

    with pytest.raises(HTTPException) as caught:
        _run_stream(monkeypatch, respond, conversation_id="missing")
    assert caught.value.status_code == 404
