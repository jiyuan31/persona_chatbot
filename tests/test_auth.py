import asyncio
import base64
import hashlib
import importlib.util
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.auth.cleanup import clean_expired_auth_data
from backend.auth.oidc import (
    OIDCConfigurationError,
    OIDCSettings,
    create_authorization_url,
    validate_id_token,
)
from backend.auth.repository import AuthRepository
from backend.auth.tokens import hash_session_token
from backend.database.base import Base
from backend.database.models import (
    AuthSession,
    Conversation,
    Message,
    User,
    UserMemorySetting,
    UserPersona,
    UserProfile,
)
from backend.dependencies import get_current_principal
from backend.auth.routes import create_guest_session, logout
from backend.database.session import get_db_session


def make_request(path: str) -> Request:
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "headers": [(b"user-agent", b"auth-test")],
            "client": ("127.0.0.1", 12345),
            "server": ("localhost", 8000),
        }
    )


def test_guest_session_is_hashed_and_logout_revokes_it(monkeypatch):
    monkeypatch.setenv("SESSION_TOKEN_PEPPER", "p" * 48)

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        async with sessions() as session:
            created = await create_guest_session(
                request=make_request("/auth/guest"),
                session=session,
            )
            token = created.access_token
            assert created.user.account_type == "guest"

            stored = await session.execute(select(AuthSession))
            auth_session = stored.scalar_one()
            assert auth_session.token_hash == hash_session_token(token)
            assert token not in auth_session.token_hash

            principal = await get_current_principal(
                request=make_request("/auth/me"),
                credentials=HTTPAuthorizationCredentials(
                    scheme="Bearer",
                    credentials=token,
                ),
                session=session,
            )
            assert principal.user_id == created.user.id
            assert principal.is_guest

            result = await logout(principal=principal, session=session)
            assert result == {"logged_out": True}
            assert (
                await AuthRepository().resolve_session(
                    session=session,
                    raw_token=token,
                )
                is None
            )
        await engine.dispose()

    asyncio.run(run())


def test_protected_dependency_rejects_missing_and_expired_tokens(monkeypatch):
    monkeypatch.setenv("SESSION_TOKEN_PEPPER", "p" * 48)

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        async with sessions() as session:
            with pytest.raises(HTTPException) as missing:
                await get_current_principal(
                    request=make_request("/users/me/profile"),
                    credentials=None,
                    session=session,
                )
            assert missing.value.status_code == 401

            repository = AuthRepository()
            async with session.begin():
                _, auth_session, token = await repository.create_guest_session(
                    session=session,
                    duration_days=1,
                )
                auth_session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
            with pytest.raises(HTTPException) as expired:
                await get_current_principal(
                    request=make_request("/users/me/profile"),
                    credentials=HTTPAuthorizationCredentials(
                        scheme="Bearer",
                        credentials=token,
                    ),
                    session=session,
                )
            assert expired.value.status_code == 401
        await engine.dispose()

    asyncio.run(run())


def test_guest_cleanup_preserves_legacy_users_without_auth_sessions():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        old = datetime.now(UTC) - timedelta(days=60)

        async with sessions() as session:
            session.add_all(
                [
                    User(
                        id="legacy-guest",
                        account_type="guest",
                        created_at=old,
                        updated_at=old,
                    ),
                    User(
                        id="expired-guest",
                        account_type="guest",
                        created_at=old,
                        updated_at=old,
                    ),
                ]
            )
            await session.flush()
            session.add(
                AuthSession(
                    user_id="expired-guest",
                    token_hash="x" * 64,
                    session_type="guest",
                    expires_at=old,
                )
            )
            await session.flush()

            await clean_expired_auth_data(session, retention_days=30)

            user_ids = set(
                (await session.execute(select(User.id))).scalars().all()
            )
            assert user_ids == {"legacy-guest"}
        await engine.dispose()

    asyncio.run(run())


def test_guest_cleanup_removes_the_guests_data_on_sqlite():
    """SQLite applies ON DELETE CASCADE only with foreign keys on: without
    them an expired guest's conversations, messages, memories and profile
    were left behind. The pass turns them on for itself only."""
    from sqlalchemy.pool import StaticPool

    from backend.auth.cleanup import run_auth_cleanup
    from backend.database.models import Conversation, Message, UserMemory, UserProfile

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        now = datetime.now(UTC)
        old = now - timedelta(days=60)

        async with sessions() as session, session.begin():
            session.add_all(
                [
                    User(id="expired-guest", account_type="guest", created_at=old, updated_at=old),
                    User(id="account-1", account_type="account"),
                ]
            )
            await session.flush()
            session.add(
                AuthSession(user_id="expired-guest", token_hash="x" * 64, session_type="guest", expires_at=old)
            )
            for owner in ("expired-guest", "account-1"):
                session.add(Conversation(id=f"{owner}-chat", user_id=owner))
                session.add(UserProfile(user_id=owner))
            await session.flush()
            for owner in ("expired-guest", "account-1"):
                session.add(
                    Message(conversation_id=f"{owner}-chat", user_id=owner, role="user", content="Hello", created_at=now)
                )
                session.add(UserMemory(user_id=owner, memory_type="routine", key="walk", value="Walks daily"))

        await run_auth_cleanup(30, bind=engine)

        async with engine.connect() as connection:
            for table in ("users", "conversations", "messages", "user_memories", "user_profiles"):
                owners = (
                    await connection.execute(text(f"SELECT {'id' if table == 'users' else 'user_id'} FROM {table}"))
                ).scalars().all()
                assert set(owners) == {"account-1"}, table
            assert (await connection.execute(text("PRAGMA foreign_key_check"))).all() == []
            # Back off for the rest of the app on the pooled connection.
            assert (await connection.execute(text("PRAGMA foreign_keys"))).scalar() == 0
        await engine.dispose()

    asyncio.run(run())


def test_guest_merge_moves_owned_data_and_keeps_account_preferences(monkeypatch):
    monkeypatch.setenv("SESSION_TOKEN_PEPPER", "p" * 48)

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        repository = AuthRepository()

        async with sessions() as session:
            async with session.begin():
                guest, guest_session, token = await repository.create_guest_session(
                    session=session,
                    duration_days=7,
                )
                account = User(id="account-1", account_type="account")
                session.add(account)
                await session.flush()
                session.add_all(
                    [
                        UserPersona(
                            user_id=guest.id,
                            values={"display_name": "Guest choice"},
                            version=1,
                            onboarding_completed=True,
                        ),
                        UserPersona(
                            user_id=account.id,
                            values={"display_name": "Account choice"},
                            version=3,
                            onboarding_completed=True,
                        ),
                        UserProfile(
                            user_id=guest.id,
                            values={"preferred_name": "Guest name"},
                            version=1,
                        ),
                        UserMemorySetting(
                            user_id=guest.id,
                            memory_enabled=False,
                            updated_at=datetime.now(UTC),
                        ),
                        UserMemorySetting(
                            user_id=account.id,
                            memory_enabled=True,
                            updated_at=datetime.now(UTC),
                        ),
                        Conversation(
                            id="guest-conversation",
                            user_id=guest.id,
                            status="active",
                        ),
                    ]
                )
                await session.flush()
                session.add(
                    Message(
                        conversation_id="guest-conversation",
                        user_id=guest.id,
                        role="user",
                        content="hello",
                        message_metadata={},
                        created_at=datetime.now(UTC),
                    )
                )

            async with session.begin():
                await repository.merge_guest_into_account(
                    session=session,
                    guest_user_id=guest.id,
                    account_user_id=account.id,
                )

            guest_after = await session.get(User, guest.id)
            account_persona = (
                await session.execute(
                    select(UserPersona).where(UserPersona.user_id == account.id)
                )
            ).scalar_one()
            moved_conversation = await session.get(
                Conversation,
                "guest-conversation",
            )
            moved_message = (
                await session.execute(
                    select(Message).where(
                        Message.conversation_id == "guest-conversation"
                    )
                )
            ).scalar_one()
            memory_setting = await session.get(UserMemorySetting, account.id)
            moved_profile = (
                await session.execute(
                    select(UserProfile).where(UserProfile.user_id == account.id)
                )
            ).scalar_one()
            await session.refresh(guest_session)
            assert guest_after is not None
            assert guest_after.merged_into_user_id == account.id
            assert guest_after.is_active is False
            assert guest_session.revoked_at is not None
            assert account_persona.values == {"display_name": "Account choice"}
            assert moved_conversation.user_id == account.id
            assert moved_message.user_id == account.id
            assert memory_setting.memory_enabled is True
            assert moved_profile.values == {"preferred_name": "Guest name"}
            assert (
                await repository.resolve_session(session=session, raw_token=token)
                is None
            )
        await engine.dispose()

    asyncio.run(run())


def test_oidc_authorization_request_uses_pkce_and_state():
    settings = OIDCSettings(
        issuer="https://issuer.example",
        client_id="client-id",
        client_secret="client-secret",
        redirect_uri="https://app.example/auth/oidc/callback",
        scopes="openid profile email",
    )
    verifier = "v" * 64
    url = create_authorization_url(
        settings=settings,
        configuration={"authorization_endpoint": "https://issuer.example/authorize"},
        redirect_uri=settings.redirect_uri,
        state="flow-id.random",
        nonce="nonce",
        code_verifier=verifier,
    )
    query = parse_qs(urlparse(url).query)
    expected_challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).rstrip(b"=").decode("ascii")
    assert query["response_type"] == ["code"]
    assert query["state"] == ["flow-id.random"]
    assert query["nonce"] == ["nonce"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["code_challenge"] == [expected_challenge]
    # The provider lists its accounts instead of signing in the last one.
    assert query["prompt"] == ["select_account"]

    no_prompt = create_authorization_url(
        settings=OIDCSettings(**{**settings.__dict__, "prompt": ""}),
        configuration={"authorization_endpoint": "https://issuer.example/authorize"},
        redirect_uri=settings.redirect_uri,
        state="flow-id.random",
        nonce="nonce",
        code_verifier=verifier,
    )
    assert "prompt" not in parse_qs(urlparse(no_prompt).query)


def test_external_identity_uses_issuer_and_subject_not_email(monkeypatch):
    monkeypatch.setenv("SESSION_TOKEN_PEPPER", "p" * 48)

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        repository = AuthRepository()
        async with sessions() as session:
            async with session.begin():
                first = await repository.find_or_create_account_user(
                    session=session,
                    issuer="https://identity.example",
                    subject="stable-subject",
                    claims={"name": "Pat", "email": "old@example.test"},
                )
            async with session.begin():
                same_identity = await repository.find_or_create_account_user(
                    session=session,
                    issuer="https://identity.example",
                    subject="stable-subject",
                    claims={"name": "Pat", "email": "new@example.test"},
                )
            async with session.begin():
                other_issuer = await repository.find_or_create_account_user(
                    session=session,
                    issuer="https://other-identity.example",
                    subject="stable-subject",
                    claims={"name": "Pat", "email": "new@example.test"},
                )
            assert first.id == same_identity.id
            assert first.id != other_issuer.id
            assert same_identity.account_type == "account"
        await engine.dispose()

    asyncio.run(run())


def test_oidc_id_token_signature_issuer_audience_and_expiry(monkeypatch):
    import backend.auth.oidc as oidc

    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(
        private_key.public_key(),
        as_dict=True,
    )
    jwk.update({"kid": "test-key", "use": "sig", "alg": "RS256"})

    class FakeResponse:
        def json(self):
            return {"keys": [jwk]}

        def raise_for_status(self):
            return None

    class FakeAsyncClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, _url):
            return FakeResponse()

    monkeypatch.setattr(
        oidc,
        "httpx",
        type("HttpxStub", (), {"AsyncClient": FakeAsyncClient}),
    )
    settings = OIDCSettings(
        issuer="https://issuer.example",
        client_id="client-id",
        client_secret="client-secret",
        redirect_uri="https://app.example/auth/oidc/callback",
        scopes="openid profile email",
    )
    configuration = {"jwks_uri": "https://issuer.example/keys"}
    payload = {
        "iss": settings.issuer,
        "aud": settings.client_id,
        "sub": "stable-subject",
        "exp": int(time.time()) + 300,
        "iat": int(time.time()),
        "nonce": "nonce-value",
    }
    valid_token = jwt.encode(
        payload,
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )

    async def run():
        claims = await validate_id_token(
            settings=settings,
            configuration=configuration,
            id_token=valid_token,
        )
        assert claims["sub"] == "stable-subject"

        invalid_issuer = jwt.encode(
            {**payload, "iss": "https://wrong.example"},
            private_key,
            algorithm="RS256",
            headers={"kid": "test-key"},
        )
        with pytest.raises(OIDCConfigurationError):
            await validate_id_token(
                settings=settings,
                configuration=configuration,
                id_token=invalid_issuer,
            )

        invalid_audience = jwt.encode(
            {**payload, "aud": "another-client"},
            private_key,
            algorithm="RS256",
            headers={"kid": "test-key"},
        )
        with pytest.raises(OIDCConfigurationError):
            await validate_id_token(
                settings=settings,
                configuration=configuration,
                id_token=invalid_audience,
            )

    asyncio.run(run())


@pytest.mark.parametrize("token_issuer", ["https://accounts.google.com", "accounts.google.com"])
def test_google_id_tokens_are_accepted_with_either_issuer_form(monkeypatch, token_issuer):
    import backend.auth.oidc as oidc

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    jwk.update({"kid": "google-key", "use": "sig", "alg": "RS256"})

    class FakeAsyncClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, _url):
            return type("Response", (), {
                "json": lambda _self: {"keys": [jwk]},
                "raise_for_status": lambda _self: None,
            })()

    monkeypatch.setattr(oidc, "httpx", type("HttpxStub", (), {"AsyncClient": FakeAsyncClient}))
    settings = OIDCSettings(
        issuer="https://accounts.google.com",
        client_id="client-id.apps.googleusercontent.com",
        client_secret="client-secret",
        redirect_uri="http://localhost:8000/auth/oidc/callback",
        scopes="openid profile email",
    )
    token = jwt.encode(
        {
            "iss": token_issuer,
            "aud": settings.client_id,
            "azp": settings.client_id,
            "sub": "google-subject",
            "exp": int(time.time()) + 300,
            "iat": int(time.time()),
            "nonce": "nonce-value",
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "google-key"},
    )

    claims = asyncio.run(validate_id_token(
        settings=settings,
        configuration={"jwks_uri": "https://www.googleapis.com/oauth2/v3/certs"},
        id_token=token,
    ))

    assert claims["sub"] == "google-subject"


def test_api_requires_a_server_issued_bearer_not_x_user_id(monkeypatch):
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

        original_overrides = app.dependency_overrides.copy()
        app.dependency_overrides[get_db_session] = override_db_session
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://test",
            ) as client:
                created = await client.post("/auth/guest")
                assert created.status_code == 200
                token = created.json()["access_token"]
                for _ in range(9):
                    extra_guest = await client.post("/auth/guest")
                    assert extra_guest.status_code == 200
                throttled_guest = await client.post("/auth/guest")
                assert throttled_guest.status_code == 429
                missing = await client.get("/auth/me")
                forged = await client.get(
                    "/auth/me",
                    headers={"X-User-ID": "user-chosen-id"},
                )
                authenticated = await client.get(
                    "/auth/me",
                    headers={"Authorization": f"Bearer {token}"},
                )
                protected_profile = await client.get(
                    "/users/me/profile",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert missing.status_code == 401
                assert forged.status_code == 401
                assert authenticated.status_code == 200
                assert protected_profile.status_code == 200
                logged_out = await client.post(
                    "/auth/logout",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert logged_out.status_code == 200
                revoked = await client.get(
                    "/auth/me",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert revoked.status_code == 401
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(original_overrides)
            await engine.dispose()

    asyncio.run(run())


def test_auth_migration_upgrades_legacy_users_and_downgrades_cleanly():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "20261018_07_user_authentication.py"
    )
    spec = importlib.util.spec_from_file_location("auth_migration", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE users (id VARCHAR(255) PRIMARY KEY, "
            "is_active BOOLEAN NOT NULL, created_at DATETIME NOT NULL, "
            "updated_at DATETIME NOT NULL)"
        )
        connection.execute(
            text(
                "INSERT INTO users (id, is_active, created_at, updated_at) "
                "VALUES ('legacy-user', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        columns = {column["name"] for column in inspect(connection).get_columns("users")}
        assert {"account_type", "display_name", "merged_into_user_id"} <= columns
        assert connection.execute(
            text("SELECT account_type FROM users WHERE id='legacy-user'")
        ).scalar_one() == "guest"
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        columns_after = {
            column["name"] for column in inspect(connection).get_columns("users")
        }
        assert "account_type" not in columns_after
    engine.dispose()
