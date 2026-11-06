import os

import pytest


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
    if request.node.get_closest_marker("background_work"):
        yield
        return
    monkeypatch.setenv("GEMINI_API_KEY", os.environ.get("GEMINI_API_KEY") or "test-key")
    import backend.main as main

    async def run_inline(coroutine):
        await coroutine

    monkeypatch.setattr(main, "_run_after_reply", run_inline)
    yield
