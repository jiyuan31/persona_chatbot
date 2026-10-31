"""Users name their saved summaries: when saving, and later with Rename."""

import asyncio

from test_conversation_api import _setup, _teardown
from test_summary_replace import conversation_with_messages, save


def test_the_name_chosen_when_saving_is_kept_and_an_empty_one_gets_a_default(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            conversation = await conversation_with_messages(main, sessions, client)
            named = await save(client, conversation, "Summary.", title="  Tuesday notes  ")
            assert named.json()["title"] == "Tuesday notes"
            unnamed = await save(client, conversation, "Summary.", title="   ")
            assert unnamed.json()["title"] == "Conversation summary"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_saved_summary_can_be_renamed_by_its_owner_only(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            conversation = await conversation_with_messages(main, sessions, client)
            entry = (await save(client, conversation, "Summary.", title="Bedtime Routines")).json()
            path = f"/users/me/summaries/{entry['id']}"

            renamed = await client.patch(path, json={"title": "  Mum's sleep tips "})
            assert renamed.status_code == 200
            assert renamed.json()["title"] == "Mum's sleep tips"
            assert renamed.json()["summary"] == "Summary."
            # Renaming is not saving again. (SQLite drops the "Z" on reading.)
            assert renamed.json()["created_at"].rstrip("Z") == entry["created_at"].rstrip("Z")

            assert (await client.patch(path, json={"title": "   "})).status_code == 422
            assert (await client.patch(path, json={"title": "x" * 201})).status_code == 422
            assert (await client.patch("/users/me/summaries/missing", json={"title": "A"})).status_code == 404

            current["user"] = "user-b"
            assert (await client.patch(path, json={"title": "Taken"})).status_code == 404
            current["user"] = "user-a"
            entries = (await client.get("/users/me/summaries")).json()["entries"]
            assert [e["title"] for e in entries] == ["Mum's sleep tips"]

            # A renamed entry stays renamed after its conversation is deleted.
            assert (await client.delete(f"/conversations/{conversation}")).status_code == 204
            assert (await client.patch(path, json={"title": "Kept"})).json()["title"] == "Kept"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
