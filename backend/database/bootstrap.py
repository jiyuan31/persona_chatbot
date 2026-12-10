"""Get the database ready for this version of the app.

    python -m backend.database.bootstrap

A database with no tables yet (a new Neon branch, say) is created from the
app's current table definitions, the same ones the tests use, and marked as
up to date for Alembic. Replaying the migrations from the first one does not
work on an empty database: the first migration builds its tables from the
current definitions, which have grown since (``safety_events`` now refers to
``game_sessions``, which that migration leaves for later), so it fails with
'relation "game_sessions" does not exist'. A database that already has tables
is upgraded with the migrations, as before (deploy/remote_update.sh).
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, pool, text
from sqlalchemy.ext.asyncio import create_async_engine

from . import models  # noqa: F401  (registers every table)
from .base import Base
from .url import async_database_url

ROOT = Path(__file__).resolve().parents[2]

# Made by migration 20261010_03 in raw SQL, so not in the table definitions:
# PostgreSQL's full-text search over the approved health sources.
KNOWLEDGE_SEARCH_INDEX = """
CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_fts
ON knowledge_chunks
USING GIN (to_tsvector('english', coalesce(heading, '') || ' ' || content))
"""


def _engine():
    # Its own engine, not backend.database.session's: each step below runs in
    # its own event loop, and a pooled asyncpg connection cannot change loops.
    url, connect_args = async_database_url(
        os.getenv("DATABASE_URL") or "sqlite+aiosqlite:///./persona_chatbot.db"
    )
    return create_async_engine(url, poolclass=pool.NullPool, connect_args=connect_args)


async def existing_tables() -> set[str]:
    engine = _engine()
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(lambda sync: set(inspect(sync).get_table_names()))
    finally:
        await engine.dispose()


async def create_tables() -> None:
    engine = _engine()
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            if connection.dialect.name == "postgresql":
                await connection.execute(text(KNOWLEDGE_SEARCH_INDEX))
    finally:
        await engine.dispose()


def main() -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    if not (asyncio.run(existing_tables()) - {"alembic_version"}):
        asyncio.run(create_tables())
        command.stamp(config, "head")
        print("New database: created every table and marked it as up to date.")
    else:
        command.upgrade(config, "head")
        print("Existing database: migrations applied.")


if __name__ == "__main__":
    main()
