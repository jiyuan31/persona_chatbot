import logging
import os
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from .base import Base

logger = logging.getLogger(__name__)

DATABASE_URL = (
    os.getenv("DATABASE_URL")
    or os.getenv("TEST_DATABASE_URL")
    or "sqlite+aiosqlite:///./persona_chatbot.db"
)

engine = create_async_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    future=True,
)

async_session_factory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def init_db() -> None:
    """Create the database schema when the configured engine is available."""
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
    except Exception:  # pragma: no cover - environment dependent
        logger.warning(
            "Database initialization skipped because the configured database is unavailable.",
            exc_info=True,
        )


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield a database session for request-scoped work."""
    async with async_session_factory() as session:
        yield session
