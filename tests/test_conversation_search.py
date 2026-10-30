"""'Find a conversation': GET /conversations?q= searches titles and the user's own messages."""
import asyncio
from datetime import UTC, datetime, timedelta

from backend.database.models import Conversation, Message

from test_conversation_api import _setup, _teardown


def test_search_finds_conversations_by_the_users_words(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            ids = {}
            for name in ("tablets", "garden", "walk", "private"):
                body = {"privacy_mode": "ephemeral"} if name == "private" else {}
                ids[name] = (await client.post("/conversations", json=body)).json()["id"]
            current["user"] = "user-b"
            ids["other"] = (await client.post("/conversations", json={})).json()["id"]
            current["user"] = "user-a"

            now = datetime.now(UTC)
            said = [
                ("tablets", "user-a", "user", "Mum keeps forgetting her TABLETS at night"),
                ("garden", "user-a", "user", "I planted tomatoes in the garden"),
                # Only the reply mentions tablets: not a match.
                ("garden", "user-a", "assistant", "Remember your tablets with water."),
                ("walk", "user-a", "user", "100% of my walks are before 9_am"),
                ("private", "user-a", "user", "my tablets are in the kitchen"),
                ("other", "user-b", "user", "my tablets are in the kitchen"),
            ]
            async with sessions() as session, session.begin():
                for index, (name, user, role, text) in enumerate(said):
                    session.add(
                        Message(
                            conversation_id=ids[name],
                            user_id=user,
                            role=role,
                            content=text,
                            created_at=now + timedelta(minutes=index),
                        )
                    )
                walk = await session.get(Conversation, ids["walk"])
                walk.title = "Morning routine"
                # Newest first, as in the list.
                (await session.get(Conversation, ids["tablets"])).last_message_at = now
                (await session.get(Conversation, ids["garden"])).last_message_at = now - timedelta(days=1)

            async def found(q):
                response = await client.get("/conversations", params={"q": q})
                assert response.status_code == 200
                return [c["id"] for c in response.json()["conversations"]]

            # Ignores case; only the user's own saved conversations.
            assert await found("tablets") == [ids["tablets"]]
            assert await found("  Mum   keeps ") == [ids["tablets"]]
            assert await found("tomatoes") == [ids["garden"]]
            # The title counts too.
            assert await found("routine") == [ids["walk"]]
            # %, _ are literal characters, not wildcards.
            assert await found("100%") == [ids["walk"]]
            assert await found("9_am") == [ids["walk"]]
            assert await found("9xam") == []
            assert await found("nothing like this") == []
            # An empty search is the ordinary list.
            assert len(await found("")) == 3
            # Message text never comes back in the results.
            response = await client.get("/conversations", params={"q": "tablets"})
            assert response.json()["conversations"][0]["preview"] is None
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
