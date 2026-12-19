import os
import tempfile
from pathlib import Path

import pytest

# The tests' own database, set before anything imports the app: without it,
# code that uses the app's shared engine (backend/database/session.py) ran
# against DATABASE_URL from .env: first the development SQLite file, then a
# Neon branch, where an asyncpg connection left from one test's event loop
# broke the next ("Event loop is closed"). Tests that build their own
# databases are unaffected.
_TEST_DATABASE = Path(tempfile.mkdtemp(prefix="persona-tests-")) / "tests.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TEST_DATABASE.as_posix()}"
os.environ.pop("TEST_DATABASE_URL", None)

# Never the real models either. The app loads .env without overriding what
# is already set, so these win: with the developer's keys passed through,
# a test that left memory on sent the edited message to Gemini, which
# rightly offered "Prefers short answers", and the test failed only where a
# real key was set (and every run spent quota). Tests that need a model
# fake it; test_llm_router sets its own keys.
os.environ["GEMINI_API_KEY"] = "test-key"
os.environ["GEMINI_API_KEYS"] = ""
os.environ["OPENAI_API_KEY"] = ""
os.environ["LLM_ROUTES_JSON"] = ""


@pytest.fixture(scope="session", autouse=True)
def test_database_tables():
    """Every table, created once in the tests' own database file."""
    from sqlalchemy import create_engine

    from backend.database import models  # noqa: F401
    from backend.database.base import Base

    engine = create_engine(f"sqlite:///{_TEST_DATABASE.as_posix()}")
    Base.metadata.create_all(engine)
    engine.dispose()
    yield


@pytest.fixture(autouse=True)
def conversation_state_in_memory(monkeypatch):
    """Keep the shared conversation state in memory during tests.

    The app's repository writes to the database behind DATABASE_URL (the
    development database when none is set), while tests build their own
    in-memory databases. Tests of the stored state pass their own factory.
    """
    from backend.gmmar.state_repository import conversation_state_repository

    monkeypatch.setattr(conversation_state_repository, "session_factory", None)
    yield


@pytest.fixture(autouse=True)
def after_reply_work_runs_inline(request, monkeypatch):
    """Run /chat's after-reply work (memory extraction, summaries) inline.

    The API tests share one in-memory SQLite connection, so a background
    task writing while the next request runs would collide on it. Tests
    marked ``background_work`` keep the real background scheduling.

    Model calls are not recorded (backend/llm/usage.py): that would write
    to the app's own database from a background task.
    """
    monkeypatch.setenv("MODEL_CALL_LOG", "off")
    # Never the real weather service (backend/weather); its tests turn it on
    # with a stand-in for the network.
    monkeypatch.setenv("WEATHER_LOOKUP", "off")
    if request.node.get_closest_marker("background_work"):
        yield
        return
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run_inline(coroutine):
        await coroutine

    monkeypatch.setattr(main, "_run_after_reply", run_inline)
    yield
