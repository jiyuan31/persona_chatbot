"""Send feedback: problems and suggestions about the app itself, written on
their own page (not a rating of one reply; see test_feedback.py)."""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.auth.cleanup import clean_expired_auth_data
from backend.auth.repository import AuthRepository
from backend.database.base import Base
from backend.database.models import AppFeedback, AppFeedbackImage, AuthSession, User
from backend.feedback.inbox import format_inbox, load_feedback, save_images
from backend.feedback.routes import MAXIMUM_APP_FEEDBACK_PER_DAY
from test_conversation_api import _setup, _teardown


async def _rows(sessions):
    async with sessions() as session:
        return list((await session.execute(select(AppFeedback))).scalars())


def test_send_and_list_feedback(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            sent = await client.post(
                "/users/me/feedback",
                data={
                    "kind": "problem",
                    "area": "reminders",
                    "message": "  The reminder   came an hour late.\n\n\nIt was set for 8.  ",
                },
                headers={"User-Agent": "TestBrowser/1.0"},
            )
            assert sent.status_code == 201
            body = sent.json()
            assert body["kind"] == "problem"
            assert body["area"] == "reminders"
            # Spaces are tidied and blank lines dropped; the line break stays.
            assert body["message"] == "The reminder came an hour late.\nIt was set for 8."

            idea = await client.post("/users/me/feedback", data={"kind": "suggestion", "message": "Bigger buttons"})
            assert idea.status_code == 201
            assert idea.json()["area"] is None

            listed = await client.get("/users/me/feedback")
            assert listed.status_code == 200
            assert [item["message"] for item in listed.json()["items"]] == [
                "Bigger buttons",
                "The reminder came an hour late.\nIt was set for 8.",
            ]

            [first, _] = sorted(await _rows(sessions), key=lambda row: row.created_at)
            assert first.user_id == "user-a"
            assert first.user_agent == "TestBrowser/1.0"

            # Another user sees none of it.
            current["user"] = "user-b"
            assert (await client.get("/users/me/feedback")).json()["items"] == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_feedback_that_is_refused(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            for payload in (
                {"kind": "problem", "message": ""},
                {"kind": "problem", "message": "   \n  "},
                {"kind": "praise", "message": "Lovely"},
                {"kind": "problem", "area": "kitchen", "message": "Broken"},
                {"kind": "suggestion", "message": "x" * 2001},
            ):
                response = await client.post("/users/me/feedback", data=payload)
                assert response.status_code == 422, payload
            assert await _rows(sessions) == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def test_pictures_are_sent_listed_and_shown_only_to_their_sender(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            sent = await client.post(
                "/users/me/feedback",
                data={"kind": "problem", "message": "The button is hidden"},
                # The declared type is ignored: the bytes say what it is.
                files=[("images", ("shot.png", PNG, "image/png")), ("images", ("photo", JPEG, "application/octet-stream"))],
            )
            assert sent.status_code == 201
            first, second = [image["id"] for image in sent.json()["images"]]

            [item] = (await client.get("/users/me/feedback")).json()["items"]
            assert [image["id"] for image in item["images"]] == [first, second]

            shown = await client.get(f"/users/me/feedback/images/{first}")
            assert shown.status_code == 200
            assert shown.headers["content-type"] == "image/png"
            assert shown.headers["cache-control"] == "private, max-age=86400"
            assert shown.content == PNG
            assert (await client.get(f"/users/me/feedback/images/{second}")).headers["content-type"] == "image/jpeg"

            # Without pictures, a report has none.
            plain = await client.post("/users/me/feedback", data={"kind": "suggestion", "message": "Hi"})
            assert plain.json()["images"] == []

            current["user"] = "user-b"
            hidden = await client.get(f"/users/me/feedback/images/{first}")
            assert hidden.status_code == 404
            assert hidden.json()["detail"]["code"] == "IMAGE_NOT_FOUND"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_pictures_that_are_refused(monkeypatch):
    monkeypatch.setattr("backend.feedback.routes.MAXIMUM_APP_FEEDBACK_IMAGE_BYTES", 100)

    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            cases = (
                ([("images", (f"{n}.png", PNG, "image/png")) for n in range(4)], 422, "TOO_MANY_IMAGES"),
                ([("images", ("big.png", PNG + b"\x00" * 100, "image/png"))], 413, "IMAGE_TOO_LARGE"),
                # A GIF, and a script named like a picture.
                ([("images", ("a.gif", b"GIF89a" + b"\x00" * 10, "image/gif"))], 415, "NOT_AN_IMAGE"),
                ([("images", ("x.png", b"<script>alert(1)</script>", "image/png"))], 415, "NOT_AN_IMAGE"),
                ([("images", ("empty.png", b"", "image/png"))], 415, "NOT_AN_IMAGE"),
            )
            for files, status, code in cases:
                response = await client.post("/users/me/feedback", data={"kind": "problem", "message": "Broken"}, files=files)
                assert response.status_code == status, code
                assert response.json()["detail"]["code"] == code
            # Nothing is kept from a refused report.
            assert await _rows(sessions) == []
            async with sessions() as session:
                assert list((await session.execute(select(AppFeedbackImage))).scalars()) == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_days_feedback_is_limited(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            # Sent more than a day ago: not counted.
            async with sessions() as session, session.begin():
                session.add(
                    AppFeedback(
                        user_id="user-a",
                        kind="problem",
                        message="Old",
                        created_at=datetime.now(UTC) - timedelta(days=2),
                    )
                )
            for number in range(MAXIMUM_APP_FEEDBACK_PER_DAY):
                response = await client.post("/users/me/feedback", data={"kind": "suggestion", "message": f"Idea {number}"})
                assert response.status_code == 201
            refused = await client.post("/users/me/feedback", data={"kind": "suggestion", "message": "One more"})
            assert refused.status_code == 429
            assert refused.json()["detail"]["code"] == "TOO_MUCH_FEEDBACK"

            # The limit is per user.
            current["user"] = "user-b"
            assert (await client.post("/users/me/feedback", data={"kind": "problem", "message": "Hi"})).status_code == 201
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_signing_in_moves_a_guests_feedback(monkeypatch):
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
                session.add(AppFeedback(user_id=guest.id, kind="problem", message="Broken", created_at=datetime.now(UTC)))
            async with session.begin():
                await repository.merge_guest_into_account(
                    session=session, guest_user_id=guest.id, account_user_id="account-1"
                )
        [row] = await _rows(sessions)
        assert row.user_id == "account-1"
        await engine.dispose()

    asyncio.run(run())


def test_feedback_outlives_an_expired_guest():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        old = datetime.now(UTC) - timedelta(days=60)
        async with sessions() as session:
            session.add(User(id="expired-guest", account_type="guest", created_at=old, updated_at=old))
            await session.flush()
            session.add(AuthSession(user_id="expired-guest", token_hash="x" * 64, session_type="guest", expires_at=old))
            session.add(AppFeedback(user_id="expired-guest", kind="suggestion", message="Keep this", created_at=old))
            await session.flush()

            await clean_expired_auth_data(session, retention_days=30)
            await session.commit()

        async with sessions() as session:
            assert (await session.get(User, "expired-guest")) is None
        [row] = await _rows(sessions)
        assert row.message == "Keep this"
        assert row.user_id is None
        await engine.dispose()

    asyncio.run(run())


def test_inbox_lists_newest_first_without_who_sent_it():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        now = datetime.now(UTC)
        async with sessions() as session, session.begin():
            session.add_all(
                [
                    AppFeedback(kind="problem", area="games", message="Stuck\non level 2", created_at=now - timedelta(days=3)),
                    AppFeedback(kind="suggestion", message="Dark mode", created_at=now),
                ]
            )
        async with sessions() as session:
            items = await load_feedback(session)
            assert [item["message"] for item in items] == ["Dark mode", "Stuck\non level 2"]
            assert "user_id" not in items[0]
            assert [item["kind"] for item in await load_feedback(session, kind="problem")] == ["problem"]
            assert len(await load_feedback(session, since=now - timedelta(days=1))) == 1
        text = format_inbox(items)
        assert "An idea or suggestion · Not said" in text
        assert "Something went wrong · Games" in text
        assert "    on level 2" in text
        assert "picture" not in text
        await engine.dispose()

    asyncio.run(run())


def test_inbox_counts_and_saves_pictures(tmp_path):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as session, session.begin():
            report = AppFeedback(kind="problem", message="Look", created_at=datetime(2026, 11, 4, tzinfo=UTC))
            session.add(report)
            await session.flush()
            session.add_all(
                [
                    AppFeedbackImage(feedback_id=report.id, position=1, content_type="image/jpeg", data=JPEG, size=len(JPEG)),
                    AppFeedbackImage(feedback_id=report.id, position=0, content_type="image/png", data=PNG, size=len(PNG)),
                ]
            )
        async with sessions() as session:
            items = await load_feedback(session)
            assert "2 pictures (report " in format_inbox(items)
            saved = await save_images(session, items, tmp_path / "pictures")
        prefix = f"2026-11-04_{str(report.id)[:8]}"
        # In the order the user added them.
        assert [path.name for path in saved] == [f"{prefix}_1.png", f"{prefix}_2.jpg"]
        assert saved[0].read_bytes() == PNG
        await engine.dispose()

    asyncio.run(run())
