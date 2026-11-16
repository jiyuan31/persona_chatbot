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


def test_search_by_date_keeps_the_conversations_last_talked_in_then(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            ids = {}
            for name in ("nov3", "nov3_late", "nov4", "oct", "private"):
                body = {"privacy_mode": "ephemeral"} if name == "private" else {}
                ids[name] = (await client.post("/conversations", json=body)).json()["id"]
            last_talked = {
                "nov3": datetime(2026, 11, 3, 9, 0, tzinfo=UTC),
                "nov3_late": datetime(2026, 11, 3, 23, 30, tzinfo=UTC),
                "nov4": datetime(2026, 11, 4, 0, 0, tzinfo=UTC),
                "oct": datetime(2026, 10, 20, 12, 0, tzinfo=UTC),
                "private": datetime(2026, 11, 3, 10, 0, tzinfo=UTC),
            }
            async with sessions() as session, session.begin():
                for name, moment in last_talked.items():
                    (await session.get(Conversation, ids[name])).last_message_at = moment

            async def found(**params):
                response = await client.get("/conversations", params=params)
                assert response.status_code == 200
                return [c["id"] for c in response.json()["conversations"]]

            # One day: from its start, up to (not including) the next day's start.
            day = await found(since="2026-11-03T00:00:00Z", until="2026-11-04T00:00:00Z")
            assert day == [ids["nov3_late"], ids["nov3"]]
            # A month; private sessions never appear.
            month = await found(since="2026-11-01T00:00:00Z", until="2026-12-01T00:00:00Z")
            assert set(month) == {ids["nov3"], ids["nov3_late"], ids["nov4"]}
            # The user's own time zone: 3 November in UTC+8 starts at 16:00 UTC on the 2nd.
            local = await found(since="2026-11-03T00:00:00+08:00", until="2026-11-04T00:00:00+08:00")
            assert local == [ids["nov3"]]
            # A time without a zone is UTC; either end can be left open.
            assert await found(since="2026-11-04T00:00:00") == [ids["nov4"]]
            assert await found(until="2026-11-01T00:00:00Z") == [ids["oct"]]
            # Not a date: rejected, not ignored.
            response = await client.get("/conversations", params={"since": "3 November"})
            assert response.status_code == 422
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
