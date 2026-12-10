"""Mood check-ins: save one of six feelings with an optional note, list the
user's own, forget one; a guest's check-ins move into their account."""

import asyncio
import importlib.util
from pathlib import Path

import httpx
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.database.models import MoodCheckIn
from backend.database.session import get_db_session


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


def test_save_list_and_forget_check_ins(monkeypatch):
    async def body(client, sessions):
        token = (await client.post("/auth/guest")).json()["access_token"]
        first = await client.post(
            "/users/me/mood-check-ins",
            json={"feeling": "tired", "note": "  A quiet morning in the garden.  "},
            headers=bearer(token),
        )
        assert first.status_code == 201, first.text
        assert first.json()["feeling"] == "tired"
        assert first.json()["note"] == "A quiet morning in the garden."

        second = await client.post(
            "/users/me/mood-check-ins", json={"feeling": "lonely", "note": "   "}, headers=bearer(token)
        )
        assert second.json()["note"] is None

        listed = (await client.get("/users/me/mood-check-ins", headers=bearer(token))).json()["check_ins"]
        assert [c["feeling"] for c in listed] == ["lonely", "tired"]  # newest first

        forgot = await client.delete(f"/users/me/mood-check-ins/{second.json()['id']}", headers=bearer(token))
        assert forgot.status_code == 204
        listed = (await client.get("/users/me/mood-check-ins", headers=bearer(token))).json()["check_ins"]
        assert [c["feeling"] for c in listed] == ["tired"]

    run_with_client(monkeypatch, body)


def test_check_ins_reject_unknown_feelings_and_long_notes(monkeypatch):
    async def body(client, sessions):
        token = (await client.post("/auth/guest")).json()["access_token"]
        unknown = await client.post("/users/me/mood-check-ins", json={"feeling": "ecstatic"}, headers=bearer(token))
        too_long = await client.post(
            "/users/me/mood-check-ins", json={"feeling": "okay", "note": "x" * 501}, headers=bearer(token)
        )
        missing = await client.post("/users/me/mood-check-ins", json={}, headers=bearer(token))
        assert unknown.status_code == too_long.status_code == missing.status_code == 422
        assert (await client.post("/users/me/mood-check-ins", json={"feeling": "okay"})).status_code == 401

    run_with_client(monkeypatch, body)


def test_check_ins_are_private_to_their_user(monkeypatch):
    async def body(client, sessions):
        mine = (await client.post("/auth/guest")).json()["access_token"]
        theirs = (await client.post("/auth/guest")).json()["access_token"]
        saved = (
            await client.post("/users/me/mood-check-ins", json={"feeling": "sad"}, headers=bearer(mine))
        ).json()
        listed = (await client.get("/users/me/mood-check-ins", headers=bearer(theirs))).json()["check_ins"]
        assert listed == []
        assert (
            await client.delete(f"/users/me/mood-check-ins/{saved['id']}", headers=bearer(theirs))
        ).status_code == 404
        assert (await client.delete("/users/me/mood-check-ins/not-an-id", headers=bearer(mine))).status_code == 404

    run_with_client(monkeypatch, body)


def test_a_guests_check_ins_move_into_the_account_on_login(monkeypatch):
    async def body(client, sessions):
        owner = (await client.post("/auth/guest")).json()["access_token"]
        account = (
            await client.post(
                "/auth/register", json={"username": "Mary", "password": "garden-roses"}, headers=bearer(owner)
            )
        ).json()
        guest = (await client.post("/auth/guest")).json()
        await client.post(
            "/users/me/mood-check-ins", json={"feeling": "happy"}, headers=bearer(guest["access_token"])
        )
        logged_in = await client.post(
            "/auth/password-login",
            json={"username": "mary", "password": "garden-roses"},
            headers=bearer(guest["access_token"]),
        )
        assert logged_in.status_code == 200
        async with sessions() as session:
            owners = (await session.scalars(select(MoodCheckIn.user_id))).all()
        assert owners == [account["user"]["id"]]

    run_with_client(monkeypatch, body)


def test_check_in_migration_upgrades_and_downgrades():
    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "20261208_33_mood_check_ins.py"
    spec = importlib.util.spec_from_file_location("check_in_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE users (id VARCHAR(255) PRIMARY KEY)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        columns = {c["name"] for c in inspect(connection).get_columns("mood_check_ins")}
        assert {"user_id", "feeling", "note", "created_at"} <= columns
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "mood_check_ins" not in inspect(connection).get_table_names()
