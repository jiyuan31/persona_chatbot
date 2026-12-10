"""Untitled conversations get a short topic from the turn analysis."""
import asyncio
from types import SimpleNamespace

from backend.gmmar.analyzer import TITLE_INSTRUCTION, TurnAnalyzer
from backend.gmmar.models import ConversationState, TurnAnalysis, UserIntent
from backend.conversation.mood_titles import MOOD_TITLES, is_mood_title, mood_title
from backend.schemas import ChatRequest, ChatResponse
from test_edit_last_message import patch_chat, send
from test_conversation_api import _setup, _teardown


class RecordingRouter:
    def __init__(self, title):
        self.title = title
        self.calls = []

    async def generate_structured(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            value=TurnAnalysis(
                intent=UserIntent.EMOTIONAL_DISCLOSURE,
                conversation_title=self.title,
                concise_reason="test",
            )
        )


def analyze(router, *, wants_title):
    return asyncio.run(
        TurnAnalyzer(router=router).analyze(
            user_message="My knee hurt on my walk this morning.",
            state=ConversationState(),
            recent_history=[],
            wants_title=wants_title,
        )
    )


def test_the_title_is_asked_for_in_the_same_call_only_while_untitled():
    router = RecordingRouter("Knee pain on walks")
    titled = analyze(router, wants_title=True)
    assert titled.conversation_title == "Knee pain on walks"
    assert TITLE_INSTRUCTION in router.calls[0]["system_instruction"]

    # Already titled: not asked for, and a title the model added anyway is dropped.
    untouched = analyze(router, wants_title=False)
    assert untouched.conversation_title is None
    assert TITLE_INSTRUCTION not in router.calls[1]["system_instruction"]
    assert len(router.calls) == 2  # one analysis call per turn either way


def test_titles_are_tidied_and_cut_at_a_word():
    def title(value):
        return TurnAnalysis(intent=UserIntent.OTHER, conversation_title=value, concise_reason="t").conversation_title

    assert title('  "Knee   pain on walks."  ') == "Knee pain on walks"
    assert title("   ") is None
    long = title("Setting up email and video calls on my new tablet computer")
    assert len(long) <= 40 and long == "Setting up email and video calls on my"


def patch_titles(main, monkeypatch, titles, seen):
    """``respond`` gives the next title from ``titles`` when one is wanted."""
    patch_chat(main, monkeypatch)

    async def respond(**kwargs):
        seen.append(kwargs["wants_title"])
        title = titles.pop(0) if kwargs["wants_title"] else None
        return ChatResponse(message="Reply", conversation_title=title)

    monkeypatch.setattr(main.chatbot_service, "respond", respond)


def test_a_conversation_is_titled_once_it_has_a_topic_and_a_rename_is_kept(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        seen = []
        # "Hello" has no topic yet; the next message does.
        patch_titles(main, monkeypatch, [None, "Knee pain on walks"], seen)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            hello = await send(main, sessions, conversation, "Hello")
            assert hello.conversation_title is None

            knee = await send(main, sessions, conversation, "My knee hurt on my walk.")
            assert knee.conversation_title == "Knee pain on walks"
            listed = (await client.get("/conversations")).json()["conversations"]
            assert listed[0]["title"] == "Knee pain on walks"

            # Titled: later turns do not ask again.
            later = await send(main, sessions, conversation, "It is better now.")
            assert later.conversation_title == "Knee pain on walks"
            assert seen == [True, True, False]

            await client.patch(f"/conversations/{conversation}", json={"title": "My knee"})
            renamed = await send(main, sessions, conversation, "Thanks.")
            assert renamed.conversation_title == "My knee"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_rename_during_the_turn_is_not_replaced(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        patch_chat(main, monkeypatch)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]

            async def respond(**kwargs):
                # The user renames it while the reply is being written.
                await client.patch(f"/conversations/{conversation}", json={"title": "Garden"})
                return ChatResponse(message="Reply", conversation_title="Planting tomatoes")

            monkeypatch.setattr(main.chatbot_service, "respond", respond)
            result = await send(main, sessions, conversation, "I planted tomatoes today.")
            assert result.conversation_title == "Garden"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_private_sessions_are_never_titled(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        seen = []
        patch_titles(main, monkeypatch, [], seen)
        try:
            private = (await client.post("/conversations", json={"privacy_mode": "ephemeral"})).json()["id"]
            result = await send(main, sessions, private, "My knee hurt on my walk.")
            assert result.conversation_title is None
            assert seen == [False]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


async def tap_mood(main, sessions, conversation_id, mood, text):
    """A mood button under the "How are you doing today?" greeting."""
    async with sessions() as session:
        return await main.chat(
            ChatRequest(
                conversation_id=conversation_id,
                message=text,
                check_in_mood=mood,
                mood_source="greeting",
            ),
            user_id="user-a",
            session=session,
        )


def test_mood_titles_are_stand_ins_apart_from_the_analyzers_gentle_titles():
    assert mood_title("tired") == "Feeling tired today"
    assert mood_title(None) is None and mood_title("unknown") is None
    assert all(is_mood_title(title) for title in MOOD_TITLES.values())
    # The analyzer's own gentle crisis titles (TITLE_INSTRUCTION) are real titles.
    assert not is_mood_title("A hard day")
    assert not is_mood_title("Talking things through")
    assert not is_mood_title(None)


def test_a_mood_button_names_the_conversation_until_a_topic_replaces_it(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        seen = []
        # The mood turn has no topic; the next one does.
        patch_titles(main, monkeypatch, [None, None, "Trouble sleeping"], seen)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            tired = await tap_mood(main, sessions, conversation, "tired", "I’m tired.")
            assert tired.conversation_title == "Feeling tired today"
            listed = (await client.get("/conversations")).json()["conversations"]
            assert listed[0]["title"] == "Feeling tired today"

            # Still a stand-in: each turn asks for a topic until there is one.
            hello = await send(main, sessions, conversation, "Thanks for asking.")
            assert hello.conversation_title == "Feeling tired today"

            sleep = await send(main, sessions, conversation, "I keep waking up at night.")
            assert sleep.conversation_title == "Trouble sleeping"

            # A real topic is kept: later turns do not ask again.
            later = await send(main, sessions, conversation, "Maybe tea helps.")
            assert later.conversation_title == "Trouble sleeping"
            assert seen == [True, True, True, False]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_topic_in_the_mood_turn_itself_wins(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        seen = []
        patch_titles(main, monkeypatch, ["Caring for Mom"], seen)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            result = await tap_mood(main, sessions, conversation, "struggling", "I’m struggling.")
            assert result.conversation_title == "Caring for Mom"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_rename_after_a_mood_title_is_kept(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        seen = []
        patch_titles(main, monkeypatch, [None, "Planting tomatoes"], seen)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            okay = await tap_mood(main, sessions, conversation, "okay", "I’m doing okay.")
            assert okay.conversation_title == "Doing okay today"

            await client.patch(f"/conversations/{conversation}", json={"title": "Sunday chat"})
            garden = await send(main, sessions, conversation, "I planted tomatoes today.")
            assert garden.conversation_title == "Sunday chat"
            assert seen == [True, False]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_private_session_gets_no_mood_title(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        seen = []
        patch_titles(main, monkeypatch, [], seen)
        try:
            private = (await client.post("/conversations", json={"privacy_mode": "ephemeral"})).json()["id"]
            result = await tap_mood(main, sessions, private, "tired", "I’m tired.")
            assert result.conversation_title is None
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_short_topic_message_names_the_conversation_when_the_analysis_gives_no_title(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        seen = []
        # The analysis leaves the title empty both times.
        patch_titles(main, monkeypatch, [None, None, "Never asked for"], seen)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            hello = await send(main, sessions, conversation, "Hello")
            assert hello.conversation_title is None  # a greeting names nothing

            topic = await send(main, sessions, conversation, "physical activities")
            assert topic.conversation_title == "Physical activities"
            # A real title: later turns do not ask again.
            await send(main, sessions, conversation, "Walking mostly.")
            assert seen == [True, True, False]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_only_a_short_topic_is_used_as_the_user_wrote_it():
    from backend.conversation.topic_title import topic_title_from_message as title

    assert title("Physical activities") == "Physical activities"
    assert title("knee pain on walks.") == "Knee pain on walks"
    # Not a topic as written: greetings, thanks, reply buttons, questions,
    # sentences about someone, single words, names, numbers, long messages.
    for message in (
        "Hello", "Thank you", "Keep talking", "Pause here", "What is diabetes?", "I'm tired today",
        "Gardening", "Visiting Margaret", "My 3 dogs", "Call me on 555 0100",
        "I would like to talk about my garden and the birds",
    ):
        assert title(message) is None, message
