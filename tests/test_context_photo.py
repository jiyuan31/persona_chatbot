"""A new conversation can start from an album photo ("Talk about this photo"):
the greeting asks about it, and its title, date and story, never the picture,
are given to the model as background until the user stops it."""

import asyncio
from uuid import uuid4

from backend.conversation.greeting import render_greeting
from backend.database.models import UserPhoto
from backend.gmmar.session_modes import SessionType
from backend.gmmar.initiative import FollowUpFrequency
from backend.schemas import ChatRequest, ChatResponse
from test_conversation_api import _setup, _teardown

TITLE = "Flying kites at the beach"
STORY = "My grandson Tom and I flew his red kite at Cape May."


async def add_photo(sessions, *, user_id="user-a"):
    photo_id = uuid4()
    async with sessions() as session:
        async with session.begin():
            session.add(
                UserPhoto(
                    id=photo_id,
                    user_id=user_id,
                    title=TITLE,
                    taken="Summer 1998",
                    story=STORY,
                    content_type="image/png",
                    data=b"not really a picture",
                    size=20,
                )
            )
    return str(photo_id)


def photo_context(call):
    return [c for c in call["approved_context"] if c["type"] == "photo_chosen_by_user"]


def patch_people(monkeypatch, main, calls):
    async def get_persona(_user_id, session=None):
        return {"values": {}, "onboarding_completed": True}

    async def get_avatar(_user_id, session=None):
        return {"source": "none"}

    async def get_profile(_user_id):
        return None

    async def respond(**kwargs):
        calls.append(kwargs)
        return ChatResponse(message="What a lovely day that sounds.")

    monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
    monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
    monkeypatch.setattr(main.chatbot_service, "respond", respond)
    monkeypatch.setattr(main, "safety_service", None)

    async def greeting_context(_user_id):
        return {
            "assistant_name": "Mei",
            "preferred_name": None,
            "follow_up_frequency": FollowUpFrequency.SOMETIMES,
            "mood_tracking": True,
            "check_in_frequency": "daily",
            "language": None,
        }

    monkeypatch.setattr(main.app.state, "greeting_context", greeting_context, raising=False)


def test_the_greeting_asks_about_the_photo_never_the_mood():
    for language, word in ((None, "remember most"), ("mandarin", "最记得")):
        text = render_greeting(
            session_type=SessionType.TALK,
            assistant_name="Mei",
            preferred_name="Ruth",
            follow_up_frequency=FollowUpFrequency.SOMETIMES,
            local_hour=19,
            ask_mood=True,
            language=language,
            photo_title=TITLE,
        )
        assert TITLE in text and word in text
        assert "How are you" not in text and "怎么样" not in text


def test_a_chosen_photo_is_background_until_the_user_stops_it(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        calls = []
        patch_people(monkeypatch, main, calls)
        try:
            photo_id = await add_photo(sessions)
            created = await client.post(
                "/conversations",
                json={
                    "context_photo_id": photo_id,
                    "title": TITLE,
                    "greeting": {"local_hour": 10, "variant": 0, "ask_mood": True},
                },
            )
            assert created.status_code == 201
            body = created.json()
            assert body["context_photo"] == {"id": photo_id, "title": TITLE}
            assert body["title"] == TITLE
            greeting = body["greeting_message"]
            assert TITLE in greeting["content"]
            assert not greeting["metadata"].get("asks_mood")

            preview = await client.get(f"/conversations/greeting?local_hour=10&photo_id={photo_id}")
            assert TITLE in preview.json()["message"] and preview.json()["asks_mood"] is False

            conversation = body["id"]

            async def say(text):
                async with sessions() as session:
                    await main.chat(
                        ChatRequest(conversation_id=conversation, message=text),
                        user_id="user-a",
                        session=session,
                    )

            await say("Tom was seven, and the wind was so strong.")
            [given] = photo_context(calls[-1])
            assert (given["title"], given["taken"], given["story"]) == (TITLE, "Summer 1998", STORY)
            assert "cannot see the picture" in given["note"]
            assert "data" not in given

            stopped = await client.patch(f"/conversations/{conversation}", json={"clear_context": True})
            assert stopped.json()["context_photo"] is None
            await say("We had ice cream after.")
            assert photo_context(calls[-1]) == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_only_the_users_own_photo_can_be_used(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            theirs = await add_photo(sessions, user_id="user-b")
            for photo_id in (theirs, str(uuid4()), "not-an-id"):
                response = await client.post("/conversations", json={"context_photo_id": photo_id})
                assert response.status_code == 404, photo_id
                assert response.json()["detail"]["code"] == "PHOTO_NOT_FOUND"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_deleting_the_photo_stops_its_use(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            photo_id = await add_photo(sessions)
            conversation = (await client.post("/conversations", json={"context_photo_id": photo_id})).json()["id"]
            assert (await client.get(f"/conversations/{conversation}")).json()["context_photo"]["id"] == photo_id

            assert (await client.delete(f"/users/me/photos/{photo_id}")).status_code == 204
            assert (await client.get(f"/conversations/{conversation}")).json()["context_photo"] is None
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


# --- Adding to the photo's story -------------------------------------------------


class _FakeRouter:
    def __init__(self, addition):
        self.addition = addition
        self.calls = []

    async def generate_structured(self, **kwargs):
        from types import SimpleNamespace

        from backend.photos.story import PhotoStoryDraft

        self.calls.append(kwargs)
        return SimpleNamespace(value=PhotoStoryDraft(addition=self.addition))


def test_the_draft_is_the_users_words_and_skips_the_greeting():
    from backend.photos.story import PhotoStoryWriter

    router = _FakeRouter('Tom was seven and "laughed the whole time". The assistant said "what a day".')
    writer = PhotoStoryWriter(router=router)
    messages = [
        {"role": "assistant", "content": "I'd love to hear about it.", "metadata": {"greeting": True}},
        {"role": "user", "content": "Tom was seven and laughed the whole time.", "metadata": {}},
        {"role": "assistant", "content": "What a day that must have been.", "metadata": {}},
    ]
    text = asyncio.run(writer.draft(title=TITLE, taken="Summer 1998", story=STORY, messages=messages))
    # Quotation marks stay only round the user's own words.
    assert "\u201claughed the whole time\u201d" in text
    assert '"what a day"' not in text and "\u201cwhat a day\u201d" not in text
    sent = router.calls[0]["contents"]
    assert "I'd love to hear about it." not in sent and STORY in sent


def test_suggest_then_add_to_the_story(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        calls = []
        patch_people(monkeypatch, main, calls)

        class Writer:
            async def draft(self, **kwargs):
                return "Tom was seven, and he laughed the whole time."

        monkeypatch.setattr(main.app.state, "photo_story_writer", Writer(), raising=False)
        try:
            photo_id = await add_photo(sessions)
            conversation = (
                await client.post("/conversations", json={"context_photo_id": photo_id, "title": TITLE})
            ).json()["id"]

            early = await client.post(f"/conversations/{conversation}/photo-story")
            assert early.status_code == 409 and early.json()["detail"]["code"] == "NOTHING_TO_ADD"

            async with sessions() as session:
                await main.chat(
                    ChatRequest(conversation_id=conversation, message="Tom was seven."),
                    user_id="user-a",
                    session=session,
                )
            suggested = await client.post(f"/conversations/{conversation}/photo-story")
            assert suggested.status_code == 200
            assert suggested.json() == {
                "photo_id": photo_id,
                "title": TITLE,
                "addition": "Tom was seven, and he laughed the whole time.",
            }

            added = await client.post(
                f"/users/me/photos/{photo_id}/story-addition", json={"text": "Tom was seven, and he laughed."}
            )
            assert added.status_code == 200
            assert added.json()["story"] == f"{STORY}\n\nTom was seven, and he laughed."

            too_long = await client.post(f"/users/me/photos/{photo_id}/story-addition", json={"text": "x" * 1990})
            assert too_long.status_code == 422

            plain = (await client.post("/conversations", json={})).json()["id"]
            not_photo = await client.post(f"/conversations/{plain}/photo-story")
            assert not_photo.status_code == 404

            current["user"] = "user-b"
            theirs = await client.post(f"/users/me/photos/{photo_id}/story-addition", json={"text": "Mine now."})
            assert theirs.status_code == 404
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())