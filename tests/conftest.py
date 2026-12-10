import os

import pytest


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
    monkeypatch.setenv("GEMINI_API_KEY", os.environ.get("GEMINI_API_KEY") or "test-key")
    import backend.main as main

    async def run_inline(coroutine):
        await coroutine

    monkeypatch.setattr(main, "_run_after_reply", run_inline)
    yield
