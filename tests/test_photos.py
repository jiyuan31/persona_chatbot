"""Photo album: add a photo with its words, list, show, edit, delete; only
PNG and JPEG; private to the user; a guest's photos move into the account."""

import asyncio
import importlib.util
from pathlib import Path

import httpx
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.database.models import UserPhoto
from backend.database.session import get_db_session

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def run_with_client(monkeypatch, body):
    monkeypatch.setenv("SESSION_TOKEN_PEPPER", "p" * 48)

    async def run():
        from backend.main import app

        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        async def override_db_session():
            async with sessions() as session:
                yield session

        original = app.dependency_overrides.copy()
        app.dependency_overrides[get_db_session] = override_db_session
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                await body(client, sessions)
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(original)
            await engine.dispose()

    asyncio.run(run())


async def add(client, token, title="Our garden", data=PNG, **fields):
    return await client.post(
        "/users/me/photos",
        data={"title": title, **fields},
        files={"image": ("photo.png", data, "image/png")},
        headers=bearer(token),
    )


def test_add_list_show_edit_and_delete_a_photo(monkeypatch):
    async def body(client, sessions):
        token = (await client.post("/auth/guest")).json()["access_token"]
        added = await add(client, token, title="  Our   garden ", taken="Summer 1975", story="  Roses everywhere. ", width="800", height="600")
        assert added.status_code == 201, added.text
        photo = added.json()
        assert photo["title"] == "Our garden"
        assert photo["taken"] == "Summer 1975"
        assert photo["story"] == "Roses everywhere."
        assert (photo["width"], photo["height"]) == (800, 600)

        second = (await add(client, token, title="Beach day", data=JPEG)).json()
        listed = (await client.get("/users/me/photos", headers=bearer(token))).json()
        assert [p["title"] for p in listed["photos"]] == ["Beach day", "Our garden"]  # newest first
        assert "data" not in listed["photos"][0]

        image = await client.get(f"/users/me/photos/{second['id']}/image", headers=bearer(token))
        assert image.status_code == 200
        assert image.headers["content-type"] == "image/jpeg"
        assert image.content == JPEG

        changed = await client.patch(
            f"/users/me/photos/{photo['id']}",
            json={"title": "Grandma's garden", "taken": "", "story": "Roses and sweet peas."},
            headers=bearer(token),
        )
        assert changed.status_code == 200
        assert changed.json()["title"] == "Grandma's garden"
        assert changed.json()["taken"] is None

        assert (await client.delete(f"/users/me/photos/{photo['id']}", headers=bearer(token))).status_code == 204
        listed = (await client.get("/users/me/photos", headers=bearer(token))).json()
        assert [p["title"] for p in listed["photos"]] == ["Beach day"]

    run_with_client(monkeypatch, body)


def test_photos_need_a_title_and_a_real_picture(monkeypatch):
    async def body(client, sessions):
        token = (await client.post("/auth/guest")).json()["access_token"]
        no_title = await add(client, token, title="   ")
        assert no_title.status_code == 422
        assert "title" in no_title.json()["detail"]["errors"]

        not_a_picture = await add(client, token, data=b"GIF89a not allowed")
        assert not_a_picture.status_code == 422
        assert "image" in not_a_picture.json()["detail"]["errors"]

        too_large = await add(client, token, data=PNG + b"\x00" * (3 * 1024 * 1024))
        assert too_large.status_code == 422

        long_story = await add(client, token, story="x" * 2001)
        assert long_story.status_code == 422
        assert (await client.post("/users/me/photos", data={"title": "x"}, files={"image": ("p.png", PNG)})).status_code == 401

    run_with_client(monkeypatch, body)


def test_photos_are_private_to_their_user(monkeypatch):
    async def body(client, sessions):
        mine = (await client.post("/auth/guest")).json()["access_token"]
        theirs = (await client.post("/auth/guest")).json()["access_token"]
        photo = (await add(client, mine)).json()
        assert (await client.get("/users/me/photos", headers=bearer(theirs))).json()["photos"] == []
        for request in (
            client.get(f"/users/me/photos/{photo['id']}/image", headers=bearer(theirs)),
            client.patch(f"/users/me/photos/{photo['id']}", json={"title": "Mine now"}, headers=bearer(theirs)),
            client.delete(f"/users/me/photos/{photo['id']}", headers=bearer(theirs)),
        ):
            assert (await request).status_code == 404
        assert (await client.get("/users/me/photos/not-an-id/image", headers=bearer(mine))).status_code == 404

    run_with_client(monkeypatch, body)


def test_a_guests_photos_move_into_the_account_on_login(monkeypatch):
    async def body(client, sessions):
        owner = (await client.post("/auth/guest")).json()["access_token"]
        account = (
            await client.post(
                "/auth/register", json={"username": "Mary", "password": "garden-roses"}, headers=bearer(owner)
            )
        ).json()
        guest = (await client.post("/auth/guest")).json()
        await add(client, guest["access_token"])
        logged_in = await client.post(
            "/auth/password-login",
            json={"username": "mary", "password": "garden-roses"},
            headers=bearer(guest["access_token"]),
        )
        assert logged_in.status_code == 200
        async with sessions() as session:
            owners = (await session.scalars(select(UserPhoto.user_id))).all()
        assert owners == [account["user"]["id"]]

    run_with_client(monkeypatch, body)


def test_photo_migration_upgrades_and_downgrades():
    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "20261208_34_user_photos.py"
    spec = importlib.util.spec_from_file_location("photo_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE users (id VARCHAR(255) PRIMARY KEY)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        columns = {c["name"] for c in inspect(connection).get_columns("user_photos")}
        assert {"user_id", "title", "taken", "story", "data", "content_type"} <= columns
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "user_photos" not in inspect(connection).get_table_names()
