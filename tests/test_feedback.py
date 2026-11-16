import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.auth.repository import AuthRepository
from backend.database.base import Base
from backend.database.models import Conversation, Message, MessageFeedback, User
from backend.feedback.report import RatingRecord, format_report, summarize
from test_conversation_api import _setup, _teardown

REPLY_METADATA = {
    "safety_level": "none",
    "gmmar_stage": "mirror",
    "question_policy": "blocked:venting",
    "repetition_adjustments": [],
    "citations": [{"source_id": "S1", "title": "Sleep", "publisher": "CDC", "url": "https://example.org"}],
    "grounding": "sources",
}


async def _conversation_with_reply(client, sessions, main, *, privacy_mode="saved"):
    created = await client.post("/conversations", json={"privacy_mode": privacy_mode})
    conversation_id = created.json()["id"]
    async with sessions() as session:
        async with session.begin():
            user_message = await main.conversation_repository.append(
                session=session,
                user_id="user-a",
                conversation_id=conversation_id,
                role="user",
                content="I slept badly again.",
            )
            reply = await main.conversation_repository.append(
                session=session,
                user_id="user-a",
                conversation_id=conversation_id,
                role="assistant",
                content="That sounds tiring. Poor sleep can wear you down.",
                metadata=REPLY_METADATA,
            )
    return conversation_id, user_message["id"], reply["id"]


async def _rows(sessions):
    async with sessions() as session:
        return list((await session.execute(select(MessageFeedback))).scalars())


def _reply_feedback(detail, reply_id):
    return next(m for m in detail["messages"] if m["id"] == reply_id)["feedback"]


def test_rate_change_and_remove_a_reply(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            conversation_id, _, reply_id = await _conversation_with_reply(client, sessions, main)
            path = f"/messages/{reply_id}/feedback"

            # Unrated replies show no rating.
            detail = (await client.get(f"/conversations/{conversation_id}")).json()
            assert _reply_feedback(detail, reply_id) is None

            down = await client.put(
                path,
                json={"rating": -1, "reasons": ["repeated", "too_long", "repeated"], "comment": "  Said   it before. "},
            )
            assert down.status_code == 200
            assert down.json()["reasons"] == ["repeated", "too_long"]
            assert down.json()["comment"] == "Said it before."

            detail = (await client.get(f"/conversations/{conversation_id}")).json()
            assert _reply_feedback(detail, reply_id)["rating"] == -1

            # Rating again replaces it; reasons only explain "Not helpful".
            up = await client.put(path, json={"rating": 1, "reasons": ["repeated"]})
            assert up.json()["rating"] == 1
            assert up.json()["reasons"] == []
            rows = await _rows(sessions)
            assert len(rows) == 1

            # The context describes the turn without copying its text.
            context = rows[0].context
            assert context["gmmar_stage"] == "mirror"
            assert context["question_policy"] == "blocked:venting"
            assert context["repetition_adjusted"] is False
            assert context["citation_count"] == 1
            assert context["session_type"] == "talk"
            assert context["privacy_mode"] == "saved"
            assert "tiring" not in str(context)
            assert "citations" not in context

            assert (await client.delete(path)).status_code == 204
            assert await _rows(sessions) == []
            # Removing it twice is fine.
            assert (await client.delete(path)).status_code == 204
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_only_the_users_own_replies_can_be_rated(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            _, user_message_id, reply_id = await _conversation_with_reply(client, sessions, main)

            # The user's own message is not a reply.
            mine = await client.put(f"/messages/{user_message_id}/feedback", json={"rating": 1})
            assert mine.status_code == 404
            # Unknown reasons, ratings and over-long comments are rejected.
            for body in (
                {"rating": -1, "reasons": ["rude"]},
                {"rating": 0},
                {"rating": -1, "comment": "x" * 501},
            ):
                response = await client.put(f"/messages/{reply_id}/feedback", json=body)
                assert response.status_code == 422, body

            current["user"] = "user-b"
            for method in ("PUT", "DELETE"):
                kwargs = {"json": {"rating": 1}} if method == "PUT" else {}
                response = await client.request(method, f"/messages/{reply_id}/feedback", **kwargs)
                assert response.status_code == 404, method
            assert await _rows(sessions) == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_rating_outlives_its_private_session_without_the_comment(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            conversation_id, _, reply_id = await _conversation_with_reply(
                client, sessions, main, privacy_mode="ephemeral"
            )
            await client.put(
                f"/messages/{reply_id}/feedback",
                json={"rating": -1, "reasons": ["misunderstood"], "comment": "about my sleep"},
            )
            assert (await client.delete(f"/conversations/{conversation_id}")).status_code == 204

            async with sessions() as session:
                assert await session.get(Conversation, conversation_id) is None
                assert list((await session.execute(select(Message))).scalars()) == []
            [row] = await _rows(sessions)
            assert row.rating == -1
            assert row.reasons == ["misunderstood"]
            assert row.comment is None
            assert row.message_id is None and row.conversation_id is None
            assert row.context["privacy_mode"] == "ephemeral"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_deleting_a_conversation_also_drops_the_mood_kept_with_its_ratings(monkeypatch):
    """Deleting a conversation deletes the moods noted in it, so the copy a
    rating keeps for evaluation goes too; the rest of the rating stays."""

    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            created = await client.post("/conversations", json={})
            conversation_id = created.json()["id"]
            async with sessions() as session:
                async with session.begin():
                    reply = await main.conversation_repository.append(
                        session=session,
                        user_id="user-a",
                        conversation_id=conversation_id,
                        role="assistant",
                        content="That sounds hard.",
                        metadata={**REPLY_METADATA, "affect": "sad", "subject": "self"},
                    )
            await client.put(f"/messages/{reply['id']}/feedback", json={"rating": 1})
            [rated] = await _rows(sessions)
            assert rated.context["affect"] == "sad"

            assert (await client.delete(f"/conversations/{conversation_id}")).status_code == 204
            [row] = await _rows(sessions)
            assert row.rating == 1
            assert "affect" not in row.context
            assert row.context["gmmar_stage"] == "mirror" and row.context["subject"] == "self"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_editing_the_last_message_keeps_the_old_replys_rating(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            conversation_id, user_message_id, reply_id = await _conversation_with_reply(client, sessions, main)
            await client.put(f"/messages/{reply_id}/feedback", json={"rating": -1, "comment": "off"})
            async with sessions() as session:
                async with session.begin():
                    removed = await main.conversation_repository.remove_last_turn(
                        session=session,
                        user_id="user-a",
                        conversation_id=conversation_id,
                        message_id=user_message_id,
                    )
            assert removed is not None and len(removed) == 2
            [row] = await _rows(sessions)
            assert row.message_id is None and row.comment is None
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_signing_in_moves_a_guests_ratings(monkeypatch):
    monkeypatch.setenv("SESSION_TOKEN_PEPPER", "p" * 48)

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        repository = AuthRepository()
        async with sessions() as session:
            async with session.begin():
                guest, _, _ = await repository.create_guest_session(session=session, duration_days=7)
                session.add(User(id="account-1", account_type="account"))
                await session.flush()
                session.add(MessageFeedback(user_id=guest.id, rating=1, reasons=[], context={}))
            async with session.begin():
                await repository.merge_guest_into_account(
                    session=session, guest_user_id=guest.id, account_user_id="account-1"
                )
            [row] = list((await session.execute(select(MessageFeedback))).scalars())
            assert row.user_id == "account-1"
        await engine.dispose()

    asyncio.run(run())


def test_report_breaks_ratings_down_by_turn():
    now = datetime.now(UTC)
    records = [
        RatingRecord(1, [], {"session_type": "talk", "gmmar_stage": "mirror", "citation_count": 2}, None, now),
        RatingRecord(-1, ["repeated", "too_long"], {"session_type": "talk", "repetition_adjusted": True}, "x", now),
        RatingRecord(-1, [], {"session_type": "journal"}, None, now - timedelta(days=1)),
    ]
    report = summarize(records, replies=10)
    assert report["overall"]["rated"] == 3
    assert report["overall"]["helpful_rate"] == round(1 / 3, 4)
    assert report["overall"]["rated_share"] == 0.3
    assert report["reasons"]["repeated"] == {"count": 1, "share_of_not_helpful": 0.5}
    assert report["not_helpful_without_reason"] == 1
    assert report["by"]["session_type"]["talk"]["helpful"] == 1
    assert report["by"]["grounding"]["with_citations"]["rated"] == 1
    assert report["by"]["repetition_adjusted"]["unchecked"]["rated"] == 2
    assert len(report["by_day"]) == 2
    text = format_report(report)
    assert "Repeated itself" in text and "3 of 10 replies rated" in text
    assert format_report(summarize([])) == "No rated replies yet."
