import logging
import os
from pathlib import Path
from typing import AsyncGenerator

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from .url import async_database_url

logger = logging.getLogger(__name__)

# Load .env before reading DATABASE_URL; main.py's load_dotenv runs after
# this module is imported, which made the app silently fall back to SQLite.
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

# A hosted Postgres address can be pasted as the service shows it (url.py).
DATABASE_URL, _CONNECT_ARGS = async_database_url(
    os.getenv("DATABASE_URL")
    or os.getenv("TEST_DATABASE_URL")
    or "sqlite+aiosqlite:///./persona_chatbot.db"
)

engine = create_async_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    future=True,
    connect_args=_CONNECT_ARGS,
)

async_session_factory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def init_db() -> None:
    """Verify database connectivity; Alembic is responsible for schema changes."""
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception:  # pragma: no cover - environment dependent
        logger.warning(
            "Database connectivity check failed during startup.",
            exc_info=True,
        )


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield a database session for request-scoped work."""
    async with async_session_factory() as session:
        yield session
