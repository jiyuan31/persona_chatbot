""""Keep this conversation": a private session becomes a saved conversation,
in the history and no longer deleted; only the user's own, and keeping a
saved one changes nothing."""

import asyncio
from datetime import UTC, datetime, timedelta

from backend.database.models import Conversation
from test_conversation_api import _setup, _teardown


async def start(client, mode="ephemeral"):
    return (await client.post("/conversations", json={"session_type": "talk", "privacy_mode": mode})).json()["id"]


async def say(main, sessions, conversation, text, user_id="user-a"):
    async with sessions() as session:
        async with session.begin():
            await main.conversation_repository.append(
                session=session, user_id=user_id, conversation_id=conversation, role="user", content=text
            )


def listed_ids(response):
    body = response.json()
    return [c["id"] for c in body.get("items", body.get("conversations", []))]


def test_a_kept_private_session_is_saved_and_not_deleted(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            conversation = await start(client)
            await say(main, sessions, conversation, "I'd like to keep this one.")
            before = await client.get("/conversations?offset=0&limit=20&status=active")
            assert conversation not in listed_ids(before)  # private: not in the history

            kept = await client.post(f"/conversations/{conversation}/keep")
            assert kept.status_code == 200, kept.text
            assert kept.json()["privacy_mode"] == "saved"
            async with sessions() as session:
                row = await session.get(Conversation, conversation)
                assert (row.privacy_mode, row.expires_at) == ("saved", None)

            after = await client.get("/conversations?offset=0&limit=20&status=active")
            assert conversation in listed_ids(after)
            # The clean-up of old private sessions leaves it alone now.
            async with sessions() as session:
                async with session.begin():
                    await main.conversation_repository.purge_expired_private(
                        session=session, now=datetime.now(UTC) + timedelta(days=30)
                    )
            assert (await client.get(f"/conversations/{conversation}")).status_code == 200
            # Messages are still there, and it can still be deleted like any saved one.
            messages = (await client.get(f"/conversations/{conversation}")).json()["messages"]
            assert [m["content"] for m in messages if m["role"] == "user"] == ["I'd like to keep this one."]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_keeping_a_saved_one_changes_nothing_and_others_cannot(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            saved = await start(client, "saved")
            again = await client.post(f"/conversations/{saved}/keep")
            assert again.status_code == 200 and again.json()["privacy_mode"] == "saved"
            assert (await client.post("/conversations/not-mine/keep")).status_code == 404
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
