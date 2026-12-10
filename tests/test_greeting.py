import asyncio
from uuid import uuid4

from backend.conversation.greeting import (
    TOPICS,
    greeting_asks_mood,
    render_greeting,
    time_of_day_hello,
    topic_label,
)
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


def test_only_the_mood_greeting_asks_how_you_are():
    # Without its buttons the question came back after a Mood check-in.
    for session_type in SessionType:
        for frequency in FollowUpFrequency:
            for variant in range(6):
                text = greet(session_type=session_type, follow_up_frequency=frequency, variant=variant)
                assert "How are you doing" not in text, (session_type, frequency, variant)


def test_the_mood_greeting_asks_how_you_are_only_where_it_fits():
    assert greet(ask_mood=True) == "Good morning, Jiyuan. I'm Mei. How are you doing today?"
    # Every variant gives the same question, so the mood buttons always fit it.
    assert greet(ask_mood=True, variant=1) == greet(ask_mood=True)
    # Journal keeps "How was your day?", which the mood buttons answer, in every variant.
    journal = greet(session_type=SessionType.JOURNAL)
    assert journal.endswith("How was your day?")
    assert greet(ask_mood=True, session_type=SessionType.JOURNAL, variant=1) == journal
    assert greeting_asks_mood(session_type=SessionType.JOURNAL, follow_up_frequency=FollowUpFrequency.SOMETIMES, ask_mood=True)
    # Not for Information or Planning, caregiving conversations, "Only when
    # needed", or with Mood tracking off: the check-in card asks there instead
    # (frontend-next/lib/moodGreeting.ts), or nothing does.
    for other in (SessionType.INFORMATION, SessionType.PLAN):
        assert greet(ask_mood=True, session_type=other) == greet(session_type=other)
        assert not greeting_asks_mood(session_type=other, follow_up_frequency=FollowUpFrequency.OFTEN, ask_mood=True)
    assert greet(ask_mood=True, focus="care") == greet(focus="care")
    quiet = FollowUpFrequency.ONLY_WHEN_NEEDED
    assert greet(ask_mood=True, follow_up_frequency=quiet) == greet(follow_up_frequency=quiet)
    assert greet(ask_mood=True, mood_tracking=False) == greet()
    assert greeting_asks_mood(session_type=SessionType.TALK, follow_up_frequency=FollowUpFrequency.OFTEN, ask_mood=True)
    assert not greeting_asks_mood(session_type=SessionType.TALK, follow_up_frequency=quiet, ask_mood=True)
    assert not greeting_asks_mood(session_type=SessionType.TALK, follow_up_frequency=FollowUpFrequency.OFTEN)
    assert not greeting_asks_mood(
        session_type=SessionType.TALK, follow_up_frequency=FollowUpFrequency.OFTEN, ask_mood=True, mood_tracking=False
    )


def test_the_check_in_card_questions_match_the_mood_sources_that_send_them():
    from backend.conversation.greeting import (
        NEW_CONVERSATION_CHECK_IN_QUESTION,
        WELCOME_BACK_QUESTION,
        check_in_card_question,
    )

    assert check_in_card_question("welcome_back") == WELCOME_BACK_QUESTION
    assert check_in_card_question("new_conversation") == NEW_CONVERSATION_CHECK_IN_QUESTION
    # The greeting's own question is already saved; a check-in question is the reply's.
    assert check_in_card_question("greeting") is None
    assert check_in_card_question("check_in") is None
    assert check_in_card_question(None) is None
    # The frontend shows the same words (frontend-next/lib/moodGreeting.ts).
    from pathlib import Path

    frontend = (Path(__file__).parents[1] / "frontend-next" / "lib" / "moodGreeting.ts").read_text(encoding="utf-8")
    assert f'WELCOME_BACK_QUESTION = "{WELCOME_BACK_QUESTION}"' in frontend
    assert f'NEW_CONVERSATION_CHECK_IN_QUESTION = "{NEW_CONVERSATION_CHECK_IN_QUESTION}"' in frontend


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

            # Not asked for, or an Information conversation: no flag.
            plain = (await client.get("/conversations/greeting", params={"session_type": "talk"})).json()
            assert plain["asks_mood"] is False
            information = (
                await client.get("/conversations/greeting", params={"session_type": "information", "ask_mood": "true"})
            ).json()
            assert information["asks_mood"] is False
            journal = (
                await client.get("/conversations/greeting", params={"session_type": "journal", "ask_mood": "true"})
            ).json()
            assert journal["asks_mood"] is True and journal["message"].endswith("How was your day?")

            # Never saved as asking in a private session: its mood is not kept.
            private = (
                await client.post(
                    "/conversations", json={"session_type": "talk", "privacy_mode": "ephemeral", "greeting": options}
                )
            ).json()
            assert private["greeting_message"]["content"] == plain_text(preview["message"])
            assert not private["greeting_message"]["metadata"].get("asks_mood")
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def plain_text(mood_greeting: str) -> str:
    """The "Talk freely" greeting variant 0 when it does not ask how the user is."""
    return mood_greeting.replace("How are you doing today?", "What's on your mind today?")


def test_the_mood_greeting_is_not_offered_with_mood_tracking_off(monkeypatch):
    async def run():
        main, engine, _sessions, client, _current = await _setup(monkeypatch)
        _fake_context(main, monkeypatch, mood_tracking=False)
        try:
            options = {"local_hour": 9, "variant": 0, "ask_mood": True}
            preview = (await client.get("/conversations/greeting", params={"session_type": "talk", **options})).json()
            assert preview["asks_mood"] is False
            assert preview["message"] == "Good morning, Jiyuan. I'm Mei. What's on your mind today?"
            created = (await client.post("/conversations", json={"session_type": "talk", "greeting": options})).json()
            assert not created["greeting_message"]["metadata"].get("asks_mood")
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


def test_a_topic_greeting_asks_one_question_about_it():
    for key in TOPICS:
        text = greet(topic=key)
        assert text.startswith("Good morning, Jiyuan. I'm Mei")
        assert text.count("?") == 1, text
        assert text != greet()
    assert topic_label("looking_back") == "Looking back"
    assert topic_label("nope") is None


def test_a_topic_only_changes_a_talk_greeting():
    assert greet(session_type=SessionType.JOURNAL, topic="worries") == greet(session_type=SessionType.JOURNAL)
    assert greet(topic="worries", focus="care") == greet(focus="care")
    assert greet(topic="nope") == greet()
    assert greet(topic="worries") != greet()


def test_a_topic_conversation_is_titled_and_its_greeting_does_not_ask_the_mood(monkeypatch):
    async def run():
        main, engine, _sessions, client, _current = await _setup(monkeypatch)
        _fake_context(main, monkeypatch)
        try:
            options = {"local_hour": 9, "variant": 0, "topic": "feeling_lonely"}
            preview = (await client.get("/conversations/greeting", params={"session_type": "talk", **options})).json()
            assert preview["asks_mood"] is False
            asked = (
                await client.get(
                    "/conversations/greeting", params={"session_type": "talk", **options, "ask_mood": "true"}
                )
            ).json()
            assert asked == preview
            created = (await client.post("/conversations", json={"session_type": "talk", "greeting": options})).json()
            assert created["greeting_message"]["content"] == preview["message"]
            assert created["greeting_message"]["metadata"]["topic"] == "feeling_lonely"
            assert not created["greeting_message"]["metadata"].get("asks_mood")
            assert created["title"] == "Feeling lonely"

            bad = await client.get("/conversations/greeting", params={"session_type": "talk", "topic": "weather"})
            assert bad.status_code == 422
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


# --- Chinese ----------------------------------------------------------------------


def test_chinese_is_greeted_in_chinese_and_english_stays_english():
    assert greet(language="mandarin") == "早上好，Jiyuan。我是Mei。你今天在想些什么？"
    assert greet(language="mandarin", local_hour=20, preferred_name=None).startswith("晚上好。我是Mei。")
    assert greet(language="mandarin", local_hour=None).startswith("你好")
    for language in ("english", None, "anything else"):
        assert greet(language=language) == "Good morning, Jiyuan. I'm Mei. What's on your mind today?"


def test_every_chinese_greeting_matches_an_english_one():
    # Same number of wordings, so a variant means the same in both languages,
    # and each asks at most one question, like the English ones.
    for session_type in SessionType:
        for frequency in FollowUpFrequency:
            english = {greet(session_type=session_type, follow_up_frequency=frequency, variant=v) for v in range(6)}
            chinese = {
                greet(session_type=session_type, follow_up_frequency=frequency, variant=v, language="mandarin")
                for v in range(6)
            }
            assert len(chinese) == len(english), (session_type, frequency)
            for text in chinese:
                assert text.count("？") + text.count("?") <= 1, text
                assert "Mei" in text and not any(word in text for word in ("Good", "Hello", "I'm"))


def test_chinese_mood_and_care_greetings():
    assert greet(language="mandarin", ask_mood=True).endswith("你今天感觉怎么样？")
    # Only the mood greeting asks how they feel, as in English.
    for variant in range(3):
        assert "感觉怎么样" not in greet(language="mandarin", variant=variant)
    assert "你照顾的那位" in greet(language="mandarin", focus="care")
    assert greet(language="mandarin", assistant_name="  ").startswith("早上好，Jiyuan。我是你的助手。")


def test_the_greeting_gets_the_profiles_language(monkeypatch):
    import backend.main as main

    async def persona(_user_id):
        return {"values": {"display_name": "Mei"}}

    async def profile(_user_id):
        return {"values": {"preferred_name": "Ruth", "language": "mandarin"}}

    async def setting(**_kwargs):
        return True

    async def frequency(**_kwargs):
        return "daily"

    monkeypatch.setattr(main, "_get_persona", persona)
    monkeypatch.setattr(main.user_profile_repository, "get_by_user", profile)
    monkeypatch.setattr(main.memory_repository, "is_mood_tracking_enabled", setting)
    monkeypatch.setattr(main.memory_repository, "get_check_in_frequency", frequency)
    context = asyncio.run(main._greeting_context("ruth"))
    assert context["language"] == "mandarin"
    text = render_greeting(session_type=SessionType.TALK, local_hour=19, variant=0, **context)
    assert text == "晚上好，Ruth。我是Mei。你今天在想些什么？"
