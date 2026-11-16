"""The mood page API (backend/mood/routes.py): see, correct and forget noted moods."""

import asyncio

from backend.conversation.repository import ConversationRepository
from backend.mood.routes import corrected_metadata, forgotten_metadata
from test_conversation_api import _setup, _teardown

repository = ConversationRepository()


async def _turn(sessions, conversation_id, user_text, reply_metadata, *, user="user-a"):
    async with sessions() as session:
        async with session.begin():
            await repository.append(
                session=session, user_id=user, conversation_id=conversation_id, role="user", content=user_text
            )
            reply = await repository.append(
                session=session,
                user_id=user,
                conversation_id=conversation_id,
                role="assistant",
                content="Thank you for telling me.",
                metadata=reply_metadata,
            )
    return reply


def test_the_history_shows_chosen_moods_and_guesses_beside_the_users_words(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            saved = (await client.post("/conversations", json={"greeting": {"local_hour": 9, "variant": 0}})).json()
            private = (await client.post("/conversations", json={"privacy_mode": "ephemeral"})).json()
            await _turn(sessions, saved["id"], "I feel on edge today.", {"affect": "worried", "subject": "self"})
            # A guess on a turn only about the person cared for is not the user's mood.
            await _turn(sessions, saved["id"], "Mum slept badly.", {"affect": "worried", "subject": "care_recipient"})
            # ...but a mood the user chose on such a turn is.
            await _turn(
                sessions,
                saved["id"],
                "Mum was up all night.",
                {"affect": "tired", "self_reported_mood": "tired", "self_reported_mood_source": "check_in",
                 "subject": "care_recipient"},
            )
            await _turn(
                sessions,
                saved["id"],
                "I’m tired.",
                {"affect": "tired", "inferred_affect": "neutral", "self_reported_mood": "tired",
                 "self_reported_mood_source": "greeting"},
            )
            await _turn(sessions, saved["id"], "Thanks.", {"subject": "unclear"})  # no mood noted
            await _turn(sessions, private["id"], "Secret.", {"affect": "sad"})  # never shown
            # Someone else's conversation is never shown either.
            current["user"] = "user-b"
            other = (await client.post("/conversations", json={})).json()
            await _turn(sessions, other["id"], "Mine.", {"affect": "sad"}, user="user-b")
            current["user"] = "user-a"

            history = (await client.get("/users/me/mood")).json()["entries"]
            assert [(e["user_words"], e["chosen"], e["guessed"]) for e in history] == [
                ("I’m tired.", "tired", "neutral"),
                ("Mum was up all night.", "tired", None),
                ("I feel on edge today.", None, "worried"),
            ]
            assert history[0]["chosen_source"] == "greeting"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_correction_and_forgetting_change_only_the_mood(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            saved = (await client.post("/conversations", json={})).json()
            reply = await _turn(
                sessions,
                saved["id"],
                "Mum was up all night.",
                {"affect": "tired", "subject": "care_recipient", "caregiver_strain": True, "low_mood": True},
            )
            entry_id = str(reply["id"])

            corrected = await client.patch(f"/users/me/mood/{entry_id}", json={"mood": "okay"})
            assert corrected.status_code == 200
            assert corrected.json()["chosen"] == "okay" and corrected.json()["guessed"] == "tired"
            history = (await client.get("/users/me/mood")).json()["entries"]
            assert history[0]["chosen"] == "okay" and history[0]["chosen_source"] == "correction"

            assert (await client.patch(f"/users/me/mood/{entry_id}", json={"mood": "fine"})).status_code == 422
            assert (await client.patch("/users/me/mood/not-an-id", json={"mood": "okay"})).status_code == 404
            current["user"] = "user-b"
            assert (await client.delete(f"/users/me/mood/{entry_id}")).status_code == 404
            current["user"] = "user-a"

            assert (await client.delete(f"/users/me/mood/{entry_id}")).status_code == 204
            assert (await client.get("/users/me/mood")).json()["entries"] == []
            # The conversation itself is still there.
            detail = (await client.get(f"/conversations/{saved['id']}")).json()
            assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
            assert (await client.delete(f"/users/me/mood/{entry_id}")).status_code == 404
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_correction_keeps_the_support_flags_in_step():
    care = {"affect": "tired", "subject": "care_recipient", "caregiver_strain": True, "low_mood": True, "gmmar_stage": "mirror"}
    okay = corrected_metadata(care, "okay")
    # "Doing okay" clears both flags, so the turn no longer counts toward a support offer.
    assert "caregiver_strain" not in okay and "low_mood" not in okay
    assert okay["affect"] == "neutral" and okay["inferred_affect"] == "tired"
    assert okay["self_reported_mood_source"] == "correction" and okay["gmmar_stage"] == "mirror"

    calm = {"affect": "neutral", "subject": "care_recipient"}
    struggling = corrected_metadata(calm, "struggling")
    assert struggling["caregiver_strain"] is True and struggling["low_mood"] is True
    # About the user themself: low mood, not caregiver strain.
    own = corrected_metadata({"affect": "neutral", "subject": "self"}, "tired")
    assert own["low_mood"] is True and "caregiver_strain" not in own
    # Correcting a mood the user already chose keeps the original guess.
    again = corrected_metadata({**okay}, "tired")
    assert again["inferred_affect"] == "tired" and again["self_reported_mood"] == "tired"


def test_forgetting_removes_every_mood_field_and_nothing_else():
    metadata = {"affect": "sad", "inferred_affect": "sad", "self_reported_mood": "struggling",
                "self_reported_mood_source": "check_in", "low_mood": True, "caregiver_strain": True,
                "subject": "self", "gmmar_stage": "mirror", "support_nudge": "run"}
    assert forgotten_metadata(metadata) == {"subject": "self", "gmmar_stage": "mirror", "support_nudge": "run"}
