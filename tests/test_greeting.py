import asyncio
from uuid import uuid4

from backend.conversation.greeting import greeting_asks_mood, render_greeting, time_of_day_hello
from backend.gmmar.initiative import FollowUpFrequency
from backend.gmmar.models import (
    ConversationState,
    GMMARStage,
    ResponseDraft,
    TurnAnalysis,
    UserIntent,
)
from backend.gmmar.orchestrator import GMMAROrchestrator
from backend.gmmar.session_modes import SessionType

from test_conversation_api import _setup, _teardown


def greet(**kwargs):
    values = {
        "session_type": SessionType.TALK,
        "assistant_name": "Mei",
        "preferred_name": "Jiyuan",
        "follow_up_frequency": FollowUpFrequency.SOMETIMES,
        "local_hour": 9,
        "variant": 0,
        **kwargs,
    }
    return render_greeting(**values)


# --- templates ---------------------------------------------------------------------

def test_greeting_uses_names_and_time_of_day():
    assert greet() == "Good morning, Jiyuan. I'm Mei. What's on your mind today?"
    assert greet(preferred_name=None, local_hour=None).startswith("Hello. I'm Mei.")
    assert [time_of_day_hello(h) for h in (4, 5, 12, 18, 23)] == [
        "Hello", "Good morning", "Good afternoon", "Good evening", "Hello",
    ]


def test_every_greeting_asks_at_most_one_question():
    for session_type in SessionType:
        for frequency in FollowUpFrequency:
            for variant in range(6):
                text = greet(session_type=session_type, follow_up_frequency=frequency, variant=variant)
                limit = 0 if frequency == FollowUpFrequency.ONLY_WHEN_NEEDED else 1
                assert text.count("?") == limit, text


def test_greeting_fits_the_session_type_and_variants_wrap():
    assert "How was your day?" in greet(session_type=SessionType.JOURNAL)
    assert "What would you like to know?" in greet(session_type=SessionType.INFORMATION)
    assert greet(variant=0) == greet(variant=3)  # three talk wordings
    assert greet(variant=0) != greet(variant=1)


def test_the_mood_greeting_asks_how_you_are_only_where_it_fits():
    assert greet(ask_mood=True) == "Good morning, Jiyuan. I'm Mei. How are you doing today?"
    # Every variant gives the same question, so the mood buttons always fit it.
    assert greet(ask_mood=True, variant=1) == greet(ask_mood=True)
    # Not for other session types, caregiving conversations or "Only when needed".
    assert greet(ask_mood=True, session_type=SessionType.JOURNAL) == greet(session_type=SessionType.JOURNAL)
    assert greet(ask_mood=True, focus="care") == greet(focus="care")
    quiet = FollowUpFrequency.ONLY_WHEN_NEEDED
    assert greet(ask_mood=True, follow_up_frequency=quiet) == greet(follow_up_frequency=quiet)
    assert greeting_asks_mood(session_type=SessionType.TALK, follow_up_frequency=FollowUpFrequency.OFTEN, ask_mood=True)
    assert not greeting_asks_mood(session_type=SessionType.TALK, follow_up_frequency=quiet, ask_mood=True)
    assert not greeting_asks_mood(session_type=SessionType.TALK, follow_up_frequency=FollowUpFrequency.OFTEN)


# --- API ---------------------------------------------------------------------------

def _fake_context(main, monkeypatch, **overrides):
    async def context(_user_id):
        return {
            "assistant_name": "Mei",
            "preferred_name": "Jiyuan",
            "follow_up_frequency": FollowUpFrequency.SOMETIMES,
            **overrides,
        }

    monkeypatch.setattr(main.app.state, "greeting_context", context, raising=False)


def test_preview_matches_the_greeting_saved_on_create(monkeypatch):
    async def run():
        main, engine, _sessions, client, _current = await _setup(monkeypatch)
        _fake_context(main, monkeypatch)
        try:
            options = {"local_hour": 19, "variant": 1}
            preview = await client.get(
                "/conversations/greeting",
                params={"session_type": "journal", **options},
            )
            assert preview.status_code == 200
            text = preview.json()["message"]
            assert text.startswith("Good evening, Jiyuan. I'm Mei")

            created = await client.post(
                "/conversations",
                json={"session_type": "journal", "greeting": options},
            )
            assert created.status_code == 201
            body = created.json()
            assert body["greeting_message"]["content"] == text
            assert body["greeting_message"]["metadata"]["greeting"] is True
            assert body["message_count"] == 1

            detail = (await client.get(f"/conversations/{body['id']}")).json()
            assert [(m["role"], m["content"]) for m in detail["messages"]] == [
                ("assistant", text)
            ]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_the_mood_greeting_is_flagged_in_the_preview_and_the_saved_greeting(monkeypatch):
    async def run():
        main, engine, _sessions, client, _current = await _setup(monkeypatch)
        _fake_context(main, monkeypatch)
        try:
            options = {"local_hour": 9, "variant": 0, "ask_mood": True}
            preview = (await client.get("/conversations/greeting", params={"session_type": "talk", **options})).json()
            assert preview["message"].endswith("How are you doing today?")
            assert preview["asks_mood"] is True
            created = (await client.post("/conversations", json={"session_type": "talk", "greeting": options})).json()
            assert created["greeting_message"]["content"] == preview["message"]
            assert created["greeting_message"]["metadata"]["asks_mood"] is True

            # Not asked for, or not a "Talk freely" conversation: no flag.
            plain = (await client.get("/conversations/greeting", params={"session_type": "talk"})).json()
            assert plain["asks_mood"] is False
            journal = (
                await client.get("/conversations/greeting", params={"session_type": "journal", "ask_mood": "true"})
            ).json()
            assert journal["asks_mood"] is False
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_no_greeting_unless_asked_and_never_twice(monkeypatch):
    async def run():
        main, engine, _sessions, client, _current = await _setup(monkeypatch)
        _fake_context(main, monkeypatch)
        try:
            plain = (await client.post("/conversations", json={})).json()
            assert plain["greeting_message"] is None
            assert plain["message_count"] == 0

            # Creating with a known id again must not add a second greeting.
            conversation_id = str(uuid4())
            payload = {"id": conversation_id, "greeting": {"variant": 0}}
            first = (await client.post("/conversations", json=payload)).json()
            again = (await client.post("/conversations", json=payload)).json()
            assert first["greeting_message"] is not None
            assert again["greeting_message"] is None
            detail = (await client.get(f"/conversations/{conversation_id}")).json()
            assert len(detail["messages"]) == 1
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_greeting_options_are_validated(monkeypatch):
    async def run():
        main, engine, _sessions, client, _current = await _setup(monkeypatch)
        _fake_context(main, monkeypatch)
        try:
            bad = await client.post("/conversations", json={"greeting": {"local_hour": 24}})
            assert bad.status_code == 422
            bad_preview = await client.get("/conversations/greeting", params={"session_type": "chat"})
            assert bad_preview.status_code == 422
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


# --- the first reply after a greeting ----------------------------------------------

class _Analyzer:
    async def analyze(self, **_):
        return TurnAnalysis(intent=UserIntent.INFORMATION_REQUEST, concise_reason="test")


class _States:
    def __init__(self):
        self.saved = None

    async def get(self, **_):
        return ConversationState()  # never greeted (e.g. lost on restart)

    async def save(self, *, state, **_):
        self.saved = state


class _Generator:
    def __init__(self):
        self.stages = []

    async def generate(self, *, stage, **_):
        self.stages.append(stage)
        return ResponseDraft(
            acknowledgment="Good question.",
            main_response="Most adults need seven or more hours.",
            question="Would you like some tips?",
            suggestions=[{"title": "Keep a schedule", "explanation": "Same bedtime each night."}],
        )


def _first_reply_stage(history):
    generator = _Generator()
    orchestrator = GMMAROrchestrator(
        analyzer=_Analyzer(), generator=generator, state_repository=_States()
    )
    result = asyncio.run(
        orchestrator.respond(
            user_id="u",
            conversation_id="c",
            user_message="How much sleep do I need?",
            persona_instruction="",
            recent_history=history,
        )
    )
    return result.gmmar_stage


def test_first_reply_after_a_greeting_is_not_another_greeting():
    greeting = {"role": "model", "text": "Good morning. I'm Mei. What's on your mind today?"}
    question = {"role": "user", "text": "How much sleep do I need?"}

    assert _first_reply_stage([question]) == GMMARStage.GREETING
    assert _first_reply_stage([greeting, question]) != GMMARStage.GREETING
