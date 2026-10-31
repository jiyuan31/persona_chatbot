"""Users rewrite a saved summary's text; the saved conversation stays as it was."""

import asyncio

from test_conversation_api import _setup, _teardown
from test_summary_replace import conversation_with_messages, save


def test_the_summary_text_can_be_rewritten_by_its_owner(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            conversation = await conversation_with_messages(main, sessions, client)
            entry = (await save(client, conversation, "Try a routine.", title="Bedtime")).json()
            path = f"/users/me/summaries/{entry['id']}"

            edited = await client.patch(path, json={"summary": "  Try a routine. The vet suggested a ThunderShirt.  "})
            assert edited.status_code == 200
            assert edited.json()["summary"] == "Try a routine. The vet suggested a ThunderShirt."
            assert edited.json()["title"] == "Bedtime"
            assert edited.json()["created_at"].rstrip("Z") == entry["created_at"].rstrip("Z")

            # Name and text together.
            both = await client.patch(path, json={"title": "Storms", "summary": "Shorter."})
            assert (both.json()["title"], both.json()["summary"]) == ("Storms", "Shorter.")

            # A summary-only entry cannot be left empty; nor can a request change nothing.
            assert (await client.patch(path, json={"summary": "   "})).status_code == 422
            assert (await client.patch(path, json={})).status_code == 422
            assert (await client.patch(path, json={"summary": "x" * 4001})).status_code == 422

            current["user"] = "user-b"
            assert (await client.patch(path, json={"summary": "Taken."})).status_code == 404
            current["user"] = "user-a"
            entries = (await client.get("/users/me/summaries")).json()["entries"]
            assert [e["summary"] for e in entries] == ["Shorter."]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_an_entry_with_its_conversation_keeps_the_conversation_unchanged(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            conversation = await conversation_with_messages(main, sessions, client)
            entry = (
                await client.post(
                    "/users/me/summaries",
                    json={"conversation_id": conversation, "kind": "entry", "summary": "First version."},
                )
            ).json()
            path = f"/users/me/summaries/{entry['id']}"

            edited = (await client.patch(path, json={"summary": "Second version."})).json()
            assert edited["transcript"] == entry["transcript"]
            # Its summary may be cleared: the conversation is still kept.
            cleared = await client.patch(path, json={"summary": ""})
            assert cleared.status_code == 200
            assert cleared.json()["summary"] is None
            assert cleared.json()["transcript"] == entry["transcript"]
            # The request has no way to change the conversation.
            ignored = await client.patch(path, json={"title": "Kept", "transcript": "Rewritten."})
            assert ignored.json()["transcript"] == entry["transcript"]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
