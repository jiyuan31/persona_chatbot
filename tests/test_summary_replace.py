"""Summarizing the same conversation again: the user chooses whether the new
summary replaces the one they saved before or is kept as another entry."""

import asyncio

from test_conversation_api import _setup, _teardown


async def conversation_with_messages(main, sessions, client):
    conversation = (await client.post("/conversations", json={})).json()["id"]
    async with sessions() as session, session.begin():
        for role, content in (
            ("user", "My mom wakes up at night. What helps?"),
            ("assistant", "A calm bedtime routine can help."),
        ):
            await main.conversation_repository.append(
                session=session,
                user_id="user-a",
                conversation_id=conversation,
                role=role,
                content=content,
            )
    return conversation


def save(client, conversation, summary, **extra):
    return client.post(
        "/users/me/summaries",
        json={"conversation_id": conversation, "kind": "summary", "summary": summary, **extra},
    )


def test_a_new_summary_can_replace_the_saved_one_or_be_kept_beside_it(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            conversation = await conversation_with_messages(main, sessions, client)
            other = await conversation_with_messages(main, sessions, client)
            first = (await save(client, conversation, "First summary.")).json()
            await save(client, other, "Another conversation.")

            # Only this conversation's saves are listed for it.
            listed = (
                await client.get("/users/me/summaries", params={"conversation_id": conversation})
            ).json()["entries"]
            assert [e["summary"] for e in listed] == ["First summary."]

            # Replace: same entry, new text, saved again just now.
            replaced = await save(
                client, conversation, "Updated summary.", replaces_entry_id=first["id"]
            )
            assert replaced.status_code == 200
            assert replaced.json()["id"] == first["id"]
            assert replaced.json()["summary"] == "Updated summary."
            assert replaced.json()["created_at"] >= first["created_at"]

            # Keep both: a second entry.
            kept = await save(client, conversation, "A second summary.")
            assert kept.status_code == 201
            listed = (
                await client.get("/users/me/summaries", params={"conversation_id": conversation})
            ).json()["entries"]
            assert sorted(e["summary"] for e in listed) == ["A second summary.", "Updated summary."]
            assert len((await client.get("/users/me/summaries")).json()["entries"]) == 3
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_only_an_own_entry_from_the_same_conversation_can_be_replaced(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            conversation = await conversation_with_messages(main, sessions, client)
            other = await conversation_with_messages(main, sessions, client)
            from_other = (await save(client, other, "Other conversation.")).json()

            # An entry from another conversation is not replaced.
            wrong = await save(client, conversation, "New.", replaces_entry_id=from_other["id"])
            assert wrong.status_code == 404
            assert (await save(client, conversation, "New.", replaces_entry_id="missing")).status_code == 404

            # Nor is another user's entry, even from a conversation of their own.
            current["user"] = "user-b"
            theirs = (await client.post("/conversations", json={})).json()["id"]
            async with sessions() as session, session.begin():
                await main.conversation_repository.append(
                    session=session, user_id="user-b", conversation_id=theirs, role="user", content="Hi"
                )
            assert (await save(client, theirs, "Taken.", replaces_entry_id=from_other["id"])).status_code == 404
            assert (await client.get("/users/me/summaries", params={"conversation_id": other})).json()["entries"] == []

            current["user"] = "user-a"
            entries = (await client.get("/users/me/summaries")).json()["entries"]
            assert [e["summary"] for e in entries] == ["Other conversation."]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
