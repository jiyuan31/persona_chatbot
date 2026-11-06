"""Counting how people start (backend/auth/events.py, backend/auth/report.py):
the Welcome screen's choices and where each sign-in was started."""

import asyncio
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.auth.report import EventRecord, format_report, summarize
from backend.auth.repository import AuthRepository
from backend.database.base import Base
from backend.database.models import LoginFlow, SignInEvent, User
from backend.database.session import get_db_session


def with_api(monkeypatch, check):
    monkeypatch.setenv("SESSION_TOKEN_PEPPER", "p" * 48)
    monkeypatch.setenv("OIDC_ISSUER", "https://issuer.example")
    monkeypatch.setenv("OIDC_CLIENT_ID", "client-id")
    monkeypatch.setenv("OIDC_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("OIDC_REDIRECT_URI", "https://app.example/auth/oidc/callback")

    async def fake_configuration(_settings):
        return {
            "authorization_endpoint": "https://issuer.example/authorize",
            "token_endpoint": "https://issuer.example/token",
            "jwks_uri": "https://issuer.example/keys",
        }

    monkeypatch.setattr("backend.auth.routes.get_oidc_configuration", fake_configuration)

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
                token = (await client.post("/auth/guest")).json()["access_token"]
                await check(client, {"Authorization": f"Bearer {token}"}, sessions)
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(original)
            await engine.dispose()

    asyncio.run(run())


def test_the_welcome_choices_are_counted_without_who(monkeypatch):
    async def check(client, auth, sessions):
        assert (await client.post("/auth/welcome-event", json={"event": "shown"}, headers=auth)).status_code == 200
        assert (await client.post("/auth/welcome-event", json={"event": "guest"}, headers=auth)).status_code == 200
        assert (await client.post("/auth/welcome-event", json={"event": "other"}, headers=auth)).status_code == 422
        assert (await client.post("/auth/welcome-event", json={"event": "shown"})).status_code == 401
        async with sessions() as session:
            events = (await session.execute(select(SignInEvent))).scalars().all()
        assert sorted((e.event, e.source) for e in events) == [
            ("welcome_guest", "welcome"),
            ("welcome_shown", "welcome"),
        ]
        # Nothing on the row says which user it was.
        assert not hasattr(SignInEvent, "user_id")

    with_api(monkeypatch, check)


def test_a_sign_in_keeps_where_it_was_started(monkeypatch):
    async def check(client, auth, sessions):
        welcome = await client.post("/auth/login/start", json={"source": "welcome"}, headers=auth)
        hint = await client.post("/auth/login/start", json={"source": "hint"}, headers=auth)
        # An older client sends no source: counted as the Account page.
        account = await client.post("/auth/login/start", json={}, headers=auth)
        bad = await client.post("/auth/login/start", json={"source": "elsewhere"}, headers=auth)
        assert welcome.status_code == hint.status_code == account.status_code == 200
        assert bad.status_code == 422
        async with sessions() as session:
            flows = {str(f.id): f.source for f in (await session.execute(select(LoginFlow))).scalars()}
            events = (await session.execute(select(SignInEvent))).scalars().all()
        assert flows == {
            welcome.json()["flow_id"]: "welcome",
            hint.json()["flow_id"]: "hint",
            account.json()["flow_id"]: "account",
        }
        assert sorted((e.event, e.source, str(e.flow_id)) for e in events) == sorted(
            [
                ("sign_in_started", "welcome", welcome.json()["flow_id"]),
                ("sign_in_started", "hint", hint.json()["flow_id"]),
                ("sign_in_started", "account", account.json()["flow_id"]),
            ]
        )

    with_api(monkeypatch, check)


def test_a_returning_account_is_told_apart_from_a_new_one():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        repository = AuthRepository()
        async with sessions() as session, session.begin():
            before = await repository.account_exists(session=session, issuer="https://i.example", subject="s")
            await repository.find_or_create_account_user(
                session=session, issuer="https://i.example", subject="s", claims={"name": "A"}
            )
            after = await repository.account_exists(session=session, issuer="https://i.example", subject="s")
            other = await repository.account_exists(session=session, issuer="https://other.example", subject="s")
            assert (await session.execute(select(User))).scalars().first() is not None
        await engine.dispose()
        return before, after, other

    assert asyncio.run(run()) == (False, True, False)


def at(day: int) -> datetime:
    return datetime(2026, 11, day, 12, tzinfo=UTC)


def test_the_report_counts_each_choice_by_week():
    records = [
        EventRecord("welcome_shown", "welcome", None, at(2)),
        EventRecord("welcome_shown", "welcome", None, at(3)),
        EventRecord("welcome_shown", "welcome", None, at(4)),
        EventRecord("welcome_shown", "welcome", None, at(10)),
        EventRecord("welcome_guest", "welcome", None, at(2)),
        EventRecord("sign_in_started", "welcome", None, at(3)),
        EventRecord("sign_in_completed", "welcome", True, at(3)),
        EventRecord("sign_in_started", "welcome", None, at(4)),
        EventRecord("sign_in_started", "welcome", None, at(10)),
        EventRecord("sign_in_completed", "welcome", False, at(10)),
        # From the note after a first save.
        EventRecord("sign_in_started", "hint", None, at(6)),
        EventRecord("sign_in_completed", "hint", False, at(6)),
        # From before sources were recorded: the Account page.
        EventRecord("sign_in_started", None, None, at(5)),
        EventRecord("sign_in_completed", None, True, at(5)),
    ]

    report = summarize(records)

    overall = report["overall"]
    assert overall["welcome_shown"] == 4
    assert overall["welcome_guest"] == 1
    assert (overall["welcome_started"], overall["welcome_finished"]) == (3, 2)
    assert (overall["welcome_returning"], overall["welcome_new"]) == (1, 1)
    assert (overall["hint_started"], overall["hint_finished"]) == (1, 1)
    assert (overall["account_started"], overall["account_finished"]) == (1, 1)
    assert overall["guest_rate"] == 0.25
    assert overall["welcome_sign_in_rate"] == 0.5
    # Weeks start on Monday: 2-8 November and 9-15 November.
    assert list(report["by_week"]) == ["2026-11-02", "2026-11-09"]
    assert report["by_week"]["2026-11-09"]["welcome_new"] == 1
    assert "sign-ins finished        2" in format_report(report)


def test_the_report_says_when_there_is_nothing_yet():
    assert format_report(summarize([])) == "No Welcome screen or sign-in events yet."
