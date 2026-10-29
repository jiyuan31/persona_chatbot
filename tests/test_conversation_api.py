import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from backend.database.base import Base
from backend.database.models import Message
from backend.games.core.models import StartGameRequest
from backend.schemas import ChatRequest


def _make_app(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main
    from backend.database.session import get_db_session
    from backend.dependencies import get_current_user_id

    return main, get_db_session, get_current_user_id


async def _setup(monkeypatch):
    main, get_db_session, get_current_user_id = _make_app(monkeypatch)
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    current = {"user": "user-a"}

    async def override_session():
        async with sessions() as session:
            yield session

    async def override_user():
        return current["user"]

    main.app.dependency_overrides[get_db_session] = override_session
    main.app.dependency_overrides[get_current_user_id] = override_user
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://test",
    )
    return main, engine, sessions, client, current


async def _teardown(main, engine, client):
    await client.aclose()
    main.app.dependency_overrides.clear()
    await engine.dispose()


def test_create_list_rename_archive_delete(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            first = await client.post("/conversations", json={})
            assert first.status_code == 201
            first_id = first.json()["id"]
            assert first.json()["title"] is None

            # A client-supplied UUID is idempotent.
            client_id = str(uuid4())
            one = await client.post("/conversations", json={"id": client_id})
            two = await client.post("/conversations", json={"id": client_id})
            assert one.json()["id"] == two.json()["id"] == client_id

            # Another user cannot claim it, and sees 404 (not 403).
            current["user"] = "user-b"
            stolen = await client.post("/conversations", json={"id": client_id})
            assert stolen.status_code == 404
            for method, path in (
                ("GET", f"/conversations/{client_id}"),
                ("PATCH", f"/conversations/{client_id}"),
                ("DELETE", f"/conversations/{client_id}"),
                ("GET", f"/conversations/{client_id}/messages?before={uuid4()}"),
            ):
                kwargs = {"json": {"title": "x"}} if method == "PATCH" else {}
                response = await client.request(method, path, **kwargs)
                assert response.status_code == 404, (method, path)
            assert (await client.get("/conversations")).json()["conversations"] == []
            current["user"] = "user-a"

            # Order is by last_message_at; renaming must not reorder.
            async with sessions() as session:
                async with session.begin():
                    from backend.database.models import Conversation

                    older = await session.get(Conversation, first_id)
                    older.last_message_at = datetime.now(UTC) - timedelta(days=1)
                    newer = await session.get(Conversation, client_id)
                    newer.last_message_at = datetime.now(UTC)
            listing = (await client.get("/conversations")).json()
            assert [c["id"] for c in listing["conversations"]] == [client_id, first_id]

            renamed = await client.patch(
                f"/conversations/{first_id}", json={"title": "  My   walk "}
            )
            assert renamed.status_code == 200
            assert renamed.json()["title"] == "My walk"
            listing = (await client.get("/conversations")).json()
            assert [c["id"] for c in listing["conversations"]] == [client_id, first_id]

            # Archive hides it; restoring brings it back.
            archived = await client.patch(
                f"/conversations/{first_id}", json={"status": "archived"}
            )
            assert archived.json()["status"] == "archived"
            active = (await client.get("/conversations")).json()["conversations"]
            assert [c["id"] for c in active] == [client_id]
            only_archived = (
                await client.get("/conversations?status=archived")
            ).json()["conversations"]
            assert [c["id"] for c in only_archived] == [first_id]
            restored = await client.patch(
                f"/conversations/{first_id}", json={"status": "active"}
            )
            assert restored.json()["status"] == "active"

            # An empty patch is rejected.
            assert (
                await client.patch(f"/conversations/{first_id}", json={})
            ).status_code == 422

            # Delete is permanent, and the conversation disappears everywhere.
            deleted = await client.delete(f"/conversations/{first_id}")
            assert deleted.status_code == 204
            assert (await client.get(f"/conversations/{first_id}")).status_code == 404
            for status in ("active", "archived"):
                rows = (
                    await client.get(f"/conversations?status={status}")
                ).json()["conversations"]
                assert first_id not in [c["id"] for c in rows]
            assert (await client.delete(f"/conversations/{first_id}")).status_code == 404
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_older_messages_pagination(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        try:
            conversation_id = (await client.post("/conversations", json={})).json()["id"]
            base = datetime.now(UTC) - timedelta(minutes=10)
            async with sessions() as session:
                async with session.begin():
                    for index in range(5):
                        session.add(
                            Message(
                                conversation_id=conversation_id,
                                user_id="user-a",
                                role="user" if index % 2 == 0 else "assistant",
                                content=f"message {index}",
                                created_at=base + timedelta(minutes=index),
                            )
                        )
            detail = (await client.get(f"/conversations/{conversation_id}")).json()
            assert [m["content"] for m in detail["messages"]] == [
                f"message {i}" for i in range(5)
            ]
            assert detail["has_older_messages"] is False
            assert detail["messages"][0]["metadata"] == {}

            anchor = detail["messages"][3]["id"]
            page = (
                await client.get(
                    f"/conversations/{conversation_id}/messages",
                    params={"before": anchor, "limit": 2},
                )
            ).json()
            assert [m["content"] for m in page["messages"]] == [
                "message 1",
                "message 2",
            ]
            assert page["has_older_messages"] is True

            rest = (
                await client.get(
                    f"/conversations/{conversation_id}/messages",
                    params={"before": page["messages"][0]["id"], "limit": 2},
                )
            ).json()
            assert [m["content"] for m in rest["messages"]] == ["message 0"]
            assert rest["has_older_messages"] is False
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_chat_game_and_activity_reject_unknown_and_foreign_ids(monkeypatch):
    main, _s, _u = _make_app(monkeypatch)

    async def get_persona(_user_id, session=None):
        return {"values": {}, "onboarding_completed": True}

    async def get_avatar(_user_id, session=None):
        return {"source": "none"}

    async def get_profile(_user_id):
        return None

    monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
    monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        main.register_games()
        try:
            async with sessions() as session:
                async with session.begin():
                    await main.conversation_repository.create(
                        session=session, user_id="owner", conversation_id="owned"
                    )

            for conversation_id in ("missing", "owned"):
                async with sessions() as session:
                    try:
                        await main.chat(
                            ChatRequest(conversation_id=conversation_id, message="Hi"),
                            user_id="intruder",
                            session=session,
                        )
                    except HTTPException as exc:
                        assert exc.status_code == 404
                        assert exc.detail["code"] == "CONVERSATION_NOT_FOUND"
                    else:
                        raise AssertionError("chat accepted an unknown conversation")

                async with sessions() as session:
                    try:
                        await main.start_game(
                            game_id="friendly_trivia",
                            request=StartGameRequest(
                                conversation_id=conversation_id, preferences={}
                            ),
                            user_id="intruder",
                            session=session,
                        )
                    except HTTPException as exc:
                        assert exc.status_code == 404
                    else:
                        raise AssertionError("game accepted an unknown conversation")
        finally:
            await engine.dispose()

    asyncio.run(run())
