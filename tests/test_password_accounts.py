"""Username and password accounts: register (a guest becomes an account),
log in (a guest's data moves into the account), and the rules."""

import asyncio
import importlib.util
from pathlib import Path

import httpx
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.auth.passwords import (
    hash_password_sync,
    normalize_username,
    password_problem,
    username_key,
    username_problem,
    verify_password_sync,
)
from backend.database.base import Base
from backend.database.models import Conversation, PasswordCredential, User
from backend.database.session import get_db_session


def test_password_hash_round_trip_and_salting():
    first = hash_password_sync("correct horse")
    second = hash_password_sync("correct horse")
    assert first.startswith("scrypt$")
    assert "correct horse" not in first
    assert first != second  # a new salt each time
    assert verify_password_sync("correct horse", first)
    assert not verify_password_sync("correct horsE", first)
    assert not verify_password_sync("anything", "not-a-hash")


def test_username_rules():
    assert normalize_username("  Mary   Smith ") == "Mary Smith"
    assert username_key("MARY smith") == username_key(" mary  Smith")
    assert username_problem("Mary Smith") is None
    assert username_problem("José_1") is None
    assert username_problem("ab") is not None
    assert username_problem("x" * 31) is not None
    assert username_problem("-mary") is not None
    assert username_problem("mary<script>") is not None
    assert password_problem("1234567") is not None
    assert password_problem("12345678") is None


@pytest.fixture
def client_factory(monkeypatch):
    monkeypatch.setenv("SESSION_TOKEN_PEPPER", "p" * 48)

    async def make():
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
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

        async def close():
            await client.aclose()
            app.dependency_overrides.clear()
            app.dependency_overrides.update(original)
            await engine.dispose()

        return client, sessions, close

    return make


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_turns_the_guest_into_an_account_and_keeps_its_data(client_factory):
    async def run():
        client, sessions, close = await client_factory()
        try:
            guest = (await client.post("/auth/guest")).json()
            async with sessions() as session, session.begin():
                session.add(Conversation(id="guest-chat", user_id=guest["user"]["id"]))

            registered = await client.post(
                "/auth/register",
                json={"username": "  Mary  Smith ", "password": "garden-roses"},
                headers=bearer(guest["access_token"]),
            )
            assert registered.status_code == 200, registered.text
            body = registered.json()
            assert body["user"]["id"] == guest["user"]["id"]
            assert body["user"]["account_type"] == "account"
            assert body["user"]["username"] == "Mary Smith"

            # The guest's token has ended; the new one is an account session.
            assert (await client.get("/auth/me", headers=bearer(guest["access_token"]))).status_code == 401
            me = (await client.get("/auth/me", headers=bearer(body["access_token"]))).json()
            assert me["user"]["username"] == "Mary Smith"

            async with sessions() as session:
                chat = await session.get(Conversation, "guest-chat")
                assert chat.user_id == guest["user"]["id"]
                stored = (await session.execute(select(PasswordCredential))).scalar_one()
                assert stored.username_key == "mary smith"
                assert "garden-roses" not in stored.password_hash

            # An account cannot register again.
            again = await client.post(
                "/auth/register",
                json={"username": "Someone Else", "password": "garden-roses"},
                headers=bearer(body["access_token"]),
            )
            assert again.status_code == 409
        finally:
            await close()

    asyncio.run(run())


def test_register_rejects_taken_names_and_bad_fields_with_messages(client_factory):
    async def run():
        client, _, close = await client_factory()
        try:
            first = (await client.post("/auth/guest")).json()["access_token"]
            second = (await client.post("/auth/guest")).json()["access_token"]
            ok = await client.post(
                "/auth/register",
                json={"username": "mary", "password": "garden-roses"},
                headers=bearer(first),
            )
            assert ok.status_code == 200

            taken = await client.post(
                "/auth/register",
                json={"username": "MARY", "password": "another-one"},
                headers=bearer(second),
            )
            assert taken.status_code == 422
            assert "taken" in taken.json()["detail"]["errors"]["username"]

            bad = await client.post(
                "/auth/register",
                json={"username": "m", "password": "short"},
                headers=bearer(second),
            )
            assert bad.status_code == 422
            assert set(bad.json()["detail"]["errors"]) == {"username", "password"}

            # Without a session there is nobody to make an account of.
            assert (
                await client.post("/auth/register", json={"username": "nobody", "password": "garden-roses"})
            ).status_code == 401
        finally:
            await close()

    asyncio.run(run())


def test_login_checks_the_password_and_moves_the_guests_data(client_factory):
    async def run():
        client, sessions, close = await client_factory()
        try:
            owner = (await client.post("/auth/guest")).json()["access_token"]
            account = (
                await client.post(
                    "/auth/register",
                    json={"username": "Mary", "password": "garden-roses"},
                    headers=bearer(owner),
                )
            ).json()
            await client.post("/auth/logout", headers=bearer(account["access_token"]))

            # Another visit: a new guest who chatted before logging in.
            guest = (await client.post("/auth/guest")).json()
            async with sessions() as session, session.begin():
                session.add(Conversation(id="before-login", user_id=guest["user"]["id"]))

            wrong = await client.post(
                "/auth/password-login",
                json={"username": "mary", "password": "garden-rose"},
                headers=bearer(guest["access_token"]),
            )
            unknown = await client.post(
                "/auth/password-login",
                json={"username": "nobody here", "password": "garden-roses"},
                headers=bearer(guest["access_token"]),
            )
            # The same answer for both: it does not say which usernames exist.
            assert wrong.status_code == unknown.status_code == 400
            assert wrong.json() == unknown.json()
            assert wrong.json()["detail"]["code"] == "LOGIN_FAILED"

            empty = await client.post("/auth/password-login", json={"username": " ", "password": ""})
            assert empty.status_code == 422

            logged_in = await client.post(
                "/auth/password-login",
                json={"username": " MARY ", "password": "garden-roses"},
                headers=bearer(guest["access_token"]),
            )
            assert logged_in.status_code == 200, logged_in.text
            body = logged_in.json()
            assert body["user"]["id"] == account["user"]["id"]
            assert body["user"]["username"] == "Mary"

            async with sessions() as session:
                moved = await session.get(Conversation, "before-login")
                assert moved.user_id == account["user"]["id"]
                old_guest = await session.get(User, guest["user"]["id"])
                assert old_guest.merged_into_user_id == account["user"]["id"]
            assert (await client.get("/auth/me", headers=bearer(guest["access_token"]))).status_code == 401

            # Without a guest session it just signs in.
            plain = await client.post(
                "/auth/password-login", json={"username": "mary", "password": "garden-roses"}
            )
            assert plain.status_code == 200
        finally:
            await close()

    asyncio.run(run())


def test_login_is_rate_limited(client_factory):
    async def run():
        client, _, close = await client_factory()
        try:
            statuses = [
                (
                    await client.post(
                        "/auth/password-login", json={"username": "nobody", "password": "wrong-password"}
                    )
                ).status_code
                for _ in range(11)
            ]
            assert statuses[:10] == [400] * 10
            assert statuses[10] == 429
        finally:
            await close()

    asyncio.run(run())


def test_config_says_password_login_is_available(client_factory):
    async def run():
        client, _, close = await client_factory()
        try:
            config = (await client.get("/auth/config")).json()
            assert config["password_login_enabled"] is True
        finally:
            await close()

    asyncio.run(run())


def test_password_migration_upgrades_and_downgrades():
    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "20261208_32_password_credentials.py"
    spec = importlib.util.spec_from_file_location("password_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE users (id VARCHAR(255) PRIMARY KEY)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        columns = {c["name"] for c in inspect(connection).get_columns("password_credentials")}
        assert {"user_id", "username", "username_key", "password_hash"} <= columns
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "password_credentials" not in inspect(connection).get_table_names()
