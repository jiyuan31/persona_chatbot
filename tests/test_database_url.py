"""A hosted Postgres address (Neon, Render) can be pasted as the service shows
it (backend/database/url.py)."""

from backend.database.url import async_database_url


def test_a_neon_address_is_made_ready_for_asyncpg():
    url, connect_args = async_database_url(
        "postgresql://neondb_owner:secret@ep-cool-sun-123456.us-east-1.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )
    assert url == (
        "postgresql+asyncpg://neondb_owner:secret@ep-cool-sun-123456.us-east-1.aws.neon.tech/neondb?ssl=require"
    )
    assert connect_args == {}


def test_a_pooled_address_turns_off_prepared_statements():
    url, connect_args = async_database_url(
        "postgres://u:p@ep-cool-sun-123456-pooler.us-east-1.aws.neon.tech/neondb?sslmode=require"
    )
    assert url.startswith("postgresql+asyncpg://u:p@ep-cool-sun-123456-pooler.")
    assert "ssl=require" in url and "prepared_statement_cache_size=0" in url
    assert connect_args == {"statement_cache_size": 0}


def test_other_addresses_are_left_as_they_are():
    for given in (
        "sqlite+aiosqlite:///./persona_chatbot.db",
        "postgresql+asyncpg://persona_user:persona_password@localhost:5432/persona_chatbot",
    ):
        assert async_database_url(given) == (given, {})
